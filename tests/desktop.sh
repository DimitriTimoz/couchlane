#!/usr/bin/env bash
# Tests of the desktop client, including its connection to a real control API.
set -euo pipefail
cd "$(dirname "$0")/.."

ready=$(mktemp)
python3 tests/dev_server.py >"$ready" &
server=$!
trap 'kill "$server"; rm -f "$ready"' EXIT
until [ -s "$ready" ]; do kill -0 "$server"; sleep 0.2; done
COUCHLANE_TEST_PORT=$(python3 -c 'import json, sys; print(json.load(open(sys.argv[1]))["port"])' "$ready")
export COUCHLANE_TEST_PORT
cargo test --manifest-path desktop-client/src-tauri/Cargo.toml --lib -- --include-ignored
