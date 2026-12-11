#!/usr/bin/env bash
# Builds the Kotlin/Wasm frontend and launches the Rust (Tauri) shell.
#
# Usage:
#   ./run_rust_engine.sh            # build frontend, then launch
#   ./run_rust_engine.sh --no-build # launch only (frontend dist already built)
#
# Logs land in ~/Library/Logs/com.bingewise.marketingstudio/marketing-studio.log
# (also viewable in the app's Logs tab).
set -euo pipefail

ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
export PATH="$HOME/.cargo/bin:$PATH"

if ! command -v cargo >/dev/null 2>&1; then
    echo "error: cargo not found. Install Rust first:" >&2
    echo "  curl --proto '=https' --tlsv1.2 -sSf https://sh.rustup.rs | sh" >&2
    exit 1
fi

if [[ "${1:-}" != "--no-build" ]]; then
    echo "==> Building frontend (Kotlin/Wasm dist)..."
    (cd "$ROOT/web" && ./gradlew wasmJsBrowserDistribution)
fi

echo "==> Starting Marketing Studio (Rust/Tauri shell)..."
cd "$ROOT/web/src-tauri"
# generate_context! embeds the frontend dist at compile time; touching main.rs
# forces cargo to re-embed a freshly built dist instead of reusing the binary.
touch src/main.rs
exec cargo run
