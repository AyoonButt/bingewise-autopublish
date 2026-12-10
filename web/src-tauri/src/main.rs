// Prevents an extra console window on Windows in release builds.
#![cfg_attr(not(debug_assertions), windows_subsystem = "windows")]

use base64::engine::general_purpose::STANDARD as BASE64;
use base64::Engine as _;
use serde::{Deserialize, Serialize};
use std::collections::HashMap;
use std::sync::OnceLock;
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
async fn proxy_http(req: ProxyRequest) -> Result<ProxyResponse, String> {
    let url = req.url.clone();
    let method = reqwest::Method::from_bytes(req.method.to_uppercase().as_bytes())
        .map_err(|e| format!("invalid method '{}': {e}", req.method))?;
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
        let bytes = BASE64
            .decode(body.as_bytes())
            .map_err(|e| format!("decode request body: {e}"))?;
        builder = builder.body(bytes);
    }

    let response = builder
        .send()
        .await
        .map_err(|e| format!("{url} failed: {e}"))?;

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
    let bytes = response
        .bytes()
        .await
        .map_err(|e| format!("read body of {url}: {e}"))?;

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

    let chosen = tauri::async_runtime::spawn_blocking(move || {
        app.dialog()
            .file()
            .set_file_name(filename)
            .blocking_save_file()
    })
    .await
    .map_err(|e| format!("save dialog failed: {e}"))?;

    let Some(file_path) = chosen else {
        return Ok(None);
    };
    let path = file_path
        .into_path()
        .map_err(|e| format!("invalid save path: {e}"))?;
    std::fs::write(&path, &bytes).map_err(|e| format!("write {}: {e}", path.display()))?;

    Ok(Some(path.display().to_string()))
}

fn main() {
    tauri::Builder::default()
        .plugin(tauri_plugin_dialog::init())
        .invoke_handler(tauri::generate_handler![proxy_http, save_download])
        .run(tauri::generate_context!())
        .expect("error while running Marketing Studio");
}
