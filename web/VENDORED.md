# Vendored: Marketing Studio

This directory is a **vendored copy** of the Marketing Studio app
(Kotlin Multiplatform / Compose Wasm UI + Rust Tauri shell in `src-tauri/`).
It is the **canonical** copy going forward — the original sibling project is
frozen and must not be edited in parallel.

## What was excluded when vendoring

- Build artifacts: `build/`, `composeApp/build/`, `src-tauri/target/`,
  `.gradle/`, `.kotlin/` (all gitignored at repo root)
- `local.properties` — contains API secrets (Bluesky, TMDB, Buffer,
  Cloudinary keys). Recreate it locally from your own records; never commit it.

## Build

```bash
# Web bundle (Wasm)
./gradlew wasmJsBrowserDistribution
# Kotlin-only check
./gradlew :composeApp:compileKotlinWasmJs :composeApp:compileTestKotlinWasmJs
# Desktop shell (needs Rust toolchain + Tauri system deps)
cargo tauri build   # run from src-tauri/ with the web bundle built first
```

## Engine contract

Runs produced here map onto the shared queue contract in the parent repo
(`../marketing/bridge.py`): `runs/EngineQueueJson.kt` serializes a
`SocialPostRun` (+ generated-asset frames) to the contract JSON, and the
Python side imports it via `python3 -m marketing --import-run <file>`.
Story-card PNG exports land in `../marketing_out/story_cards/<slug>/`.
