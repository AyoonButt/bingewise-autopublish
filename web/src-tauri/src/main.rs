// Prevents an extra console window on Windows in release builds.
#![cfg_attr(not(debug_assertions), windows_subsystem = "windows")]

use base64::engine::general_purpose::STANDARD as BASE64;
use base64::Engine as _;
use serde::{Deserialize, Serialize};
use std::collections::HashMap;
use std::io::Write as _;
use std::path::PathBuf;
use std::sync::OnceLock;
use std::time::{SystemTime, UNIX_EPOCH};
use tauri::Manager as _;
use tauri_plugin_dialog::DialogExt;

const USER_AGENT: &str =
    "Mozilla/5.0 (X11; Linux x86_64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/158.0.0.0 Safari/537.36";

/// Request headers the webview supplies that must not be forwarded verbatim.
const SKIP_REQUEST_HEADERS: [&str; 12] = [
    "host",
    "content-length",
    "connection",
    "accept-encoding",
    "origin",
    "referer",
    "user-agent",
    "sec-fetch-mode",
    "sec-fetch-site",
    "sec-fetch-dest",
    "sec-ch-ua",
    "sec-ch-ua-platform",
];

// ---------------------------------------------------------------------------
// File logging (std-only): one append-only log file in the Tauri log dir.
// Line format: `<rfc3339-utc>|<LEVEL>|<target>|<message>` (message newlines
// flattened). Read back by the `get_logs` command for the in-app Logs tab.
// ---------------------------------------------------------------------------

fn log_file_path(app: &tauri::AppHandle) -> Option<PathBuf> {
    app.path()
        .app_log_dir()
        .ok()
        .map(|dir| dir.join("marketing-studio.log"))
}

fn format_ts(secs: u64) -> String {
    let days = (secs / 86_400) as i64;
    let tod = secs % 86_400;
    let (hh, mm, ss) = (tod / 3_600, (tod % 3_600) / 60, tod % 60);
    // Civil-from-days (Howard Hinnant's algorithm), UTC.
    let z = days + 719_468;
    let era = if z >= 0 { z } else { z - 146_096 } / 146_097;
    let doe = z - era * 146_097;
    let yoe = (doe - doe / 1_460 + doe / 36_524 - doe / 146_096) / 365;
    let y = yoe + era * 400;
    let doy = doe - (365 * yoe + yoe / 4 - yoe / 100);
    let mp = (5 * doy + 2) / 153;
    let d = doy - (153 * mp + 2) / 5 + 1;
    let m = if mp < 10 { mp + 3 } else { mp - 9 };
    let y = if m <= 2 { y + 1 } else { y };
    format!("{y:04}-{m:02}-{d:02}T{hh:02}:{mm:02}:{ss:02}Z")
}

fn append_log(app: &tauri::AppHandle, level: &str, target: &str, message: &str) {
    let Some(path) = log_file_path(app) else {
        return;
    };
    if let Some(parent) = path.parent() {
        let _ = std::fs::create_dir_all(parent);
    }
    let secs = SystemTime::now()
        .duration_since(UNIX_EPOCH)
        .map(|d| d.as_secs())
        .unwrap_or(0);
    let line = format!(
        "{}|{}|{}|{}\n",
        format_ts(secs),
        level,
        target,
        message.replace('\n', " ")
    );
    let _ = std::fs::OpenOptions::new()
        .create(true)
        .append(true)
        .open(&path)
        .and_then(|mut f| f.write_all(line.as_bytes()));
}

/// Appends a frontend (Kotlin/JS) log line to the same log file, so webview
/// console errors and Rust errors live in one place (Logs tab).
#[tauri::command]
fn js_log(app: tauri::AppHandle, level: String, target: String, message: String) {
    let level = if level.is_empty() { "INFO".to_string() } else { level.to_uppercase() };
    append_log(&app, &level, &target, &message);
}

/// Returns the last `limit` log lines (newest last), or "" when no log exists yet.
#[tauri::command]
fn get_logs(app: tauri::AppHandle, limit: Option<usize>) -> Result<String, String> {
    let Some(path) = log_file_path(&app) else {
        return Err("log directory unavailable".to_string());
    };
    if !path.exists() {
        return Ok(String::new());
    }
    let content = std::fs::read_to_string(&path)
        .map_err(|e| format!("read {}: {e}", path.display()))?;
    let want = limit.unwrap_or(300).min(2_000);
    let lines: Vec<&str> = content.lines().collect();
    let start = lines.len().saturating_sub(want);
    Ok(lines[start..].join("\n"))
}

/// Truncates the log file and records the clear. Returns the log file path.
#[tauri::command]
fn clear_logs(app: tauri::AppHandle) -> Result<String, String> {
    let Some(path) = log_file_path(&app) else {
        return Err("log directory unavailable".to_string());
    };
    if let Some(parent) = path.parent() {
        std::fs::create_dir_all(parent)
            .map_err(|e| format!("create {}: {e}", parent.display()))?;
    }
    std::fs::write(&path, "")
        .map_err(|e| format!("clear {}: {e}", path.display()))?;
    append_log(&app, "INFO", "system", "log cleared");
    Ok(path.display().to_string())
}

fn http_client() -> &'static reqwest::Client {
    static CLIENT: OnceLock<reqwest::Client> = OnceLock::new();
    CLIENT.get_or_init(|| {
        reqwest::Client::builder()
            .user_agent(USER_AGENT)
            .build()
            .unwrap_or_default()
    })
}

#[derive(Deserialize)]
#[serde(rename_all = "camelCase")]
struct ProxyRequest {
    url: String,
    method: String,
    #[serde(default)]
    headers: HashMap<String, String>,
    #[serde(default)]
    body_b64: Option<String>,
}

#[derive(Serialize)]
#[serde(rename_all = "camelCase")]
struct ProxyResponse {
    status: u16,
    headers: HashMap<String, String>,
    body_b64: String,
}

/// Performs an HTTP request from the Rust side, bypassing the webview's CORS
/// restrictions. Used by the frontend fetch bridge for endpoints that send no
/// `Access-Control-Allow-Origin` header (api-bingewise.com, tastedive.com,
/// api.buffer.com) and for the relative dev-server proxy paths.
#[tauri::command]
async fn proxy_http(app: tauri::AppHandle, req: ProxyRequest) -> Result<ProxyResponse, String> {
    let url = req.url.clone();
    let method = match reqwest::Method::from_bytes(req.method.to_uppercase().as_bytes()) {
        Ok(m) => m,
        Err(e) => {
            let msg = format!("invalid method '{}': {e}", req.method);
            append_log(&app, "ERROR", "proxy_http", &msg);
            return Err(msg);
        }
    };
    let mut builder = http_client().request(method, &url);

    for (name, value) in &req.headers {
        if SKIP_REQUEST_HEADERS.contains(&name.to_ascii_lowercase().as_str()) {
            continue;
        }
        builder = builder.header(name.as_str(), value.as_str());
    }

    builder = if url.contains("//tastedive.com") {
        // tastedive.com rejects requests that do not look like a browser reading
        // its API docs page (see composeApp/webpack.config.d/proxy-headers.js).
        builder
            .header("referer", "https://tastedive.com/read/api")
            .header("origin", "https://tastedive.com")
            .header("accept", "application/json, text/plain, */*")
            .header("accept-language", "en-US,en;q=0.9")
            .header("cache-control", "no-cache")
    } else {
        builder.header("accept", "application/json, text/plain, */*")
    };

    if let Some(body) = req.body_b64.filter(|b| !b.is_empty()) {
        let bytes = match BASE64.decode(body.as_bytes()) {
            Ok(b) => b,
            Err(e) => {
                let msg = format!("decode request body: {e}");
                append_log(&app, "ERROR", "proxy_http", &msg);
                return Err(msg);
            }
        };
        builder = builder.body(bytes);
    }

    let response = match builder.send().await {
        Ok(r) => r,
        Err(e) => {
            let msg = format!("{url} failed: {e}");
            append_log(&app, "ERROR", "proxy_http", &msg);
            return Err(msg);
        }
    };

    let status = response.status().as_u16();
    let headers: HashMap<String, String> = response
        .headers()
        .iter()
        .filter_map(|(name, value)| {
            value
                .to_str()
                .ok()
                .map(|value| (name.as_str().to_string(), value.to_string()))
        })
        .collect();
    let bytes = match response.bytes().await {
        Ok(b) => b,
        Err(e) => {
            let msg = format!("read body of {url}: {e}");
            append_log(&app, "ERROR", "proxy_http", &msg);
            return Err(msg);
        }
    };

    Ok(ProxyResponse {
        status,
        headers,
        body_b64: BASE64.encode(&bytes),
    })
}

/// Asks the user where to save `body_b64` (decoded as `filename`) and writes it.
/// Returns the saved path, or `None` when the dialog was cancelled.
#[tauri::command]
async fn save_download(
    app: tauri::AppHandle,
    filename: String,
    body_b64: String,
) -> Result<Option<String>, String> {
    let bytes = BASE64
        .decode(body_b64.as_bytes())
        .map_err(|e| format!("decode download: {e}"))?;

    let app_handle = app.clone();
    let chosen = tauri::async_runtime::spawn_blocking(move || {
        app.dialog()
            .file()
            .set_file_name(filename)
            .blocking_save_file()
    })
    .await
    .map_err(|e| format!("save dialog failed: {e}"))?;

    let Some(file_path) = chosen else {
        append_log(&app_handle, "INFO", "save_download", "save dialog cancelled");
        return Ok(None);
    };
    let path = match file_path.into_path() {
        Ok(p) => p,
        Err(e) => {
            let msg = format!("invalid save path: {e}");
            append_log(&app_handle, "ERROR", "save_download", &msg);
            return Err(msg);
        }
    };
    if let Err(e) = std::fs::write(&path, &bytes) {
        let msg = format!("write {}: {e}", path.display());
        append_log(&app_handle, "ERROR", "save_download", &msg);
        return Err(msg);
    }
    append_log(
        &app_handle,
        "INFO",
        "save_download",
        &format!("saved {}", path.display()),
    );

    Ok(Some(path.display().to_string()))
}

fn main() {
    tauri::Builder::default()
        .plugin(tauri_plugin_dialog::init())
        .setup(|app| {
            append_log(app.handle(), "INFO", "startup", "Marketing Studio shell started");
            // Debug builds: auto-open the webview inspector so frontend
            // console errors are visible (right-click → Inspect also works).
            #[cfg(debug_assertions)]
            if let Some(window) = app.get_webview_window("main") {
                window.open_devtools();
            }
            Ok(())
        })
        .invoke_handler(tauri::generate_handler![
            proxy_http,
            save_download,
            js_log,
            get_logs,
            clear_logs
        ])
        .run(tauri::generate_context!())
        .expect("error while running Marketing Studio");
}
