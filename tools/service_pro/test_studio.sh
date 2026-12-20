#!/bin/bash
set -euo pipefail
if [[ $# != 1 ]]; then echo 'Usage: test_studio.sh STUDIO.app' >&2; exit 2; fi
app="$(cd "$1" && pwd)"
root="$(cd "$(dirname "$0")" && pwd)"
cd "$root/../.."
work="$(mktemp -d)"
trap 'rm -rf "$work"' EXIT
runtime="$app/Contents/Resources/Python/bin/python3.12"
codesign --verify --deep --strict "$app"
"$runtime" -B -m unittest discover -s tests
swiftc -parse-as-library "$root"/macos/Studio*.swift "$root/tests/StudioTests.swift" -o "$work/tests"
"$runtime" -B - "$work/tests" "$app/Contents/Resources" <<'PY'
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
