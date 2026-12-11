package com.bingewise.mkt.data

import kotlin.JsFun
import kotlin.js.ExperimentalWasmJsInterop
import kotlin.js.JsAny
import kotlin.js.JsString

/**
 * Installs a `window.fetch` shim that routes the dev-server proxy paths
 * (`/api`, `/lemmy`, `/bluesky`, `/tmdb`, `/tastedive`, `/buffer`) and the hosts
 * that send no CORS headers through the Rust `proxy_http` command.
 *
 * No-op outside the Tauri shell, so running under the webpack dev server (or any
 * plain browser) keeps using the dev-server proxies unchanged.
 *
 * @return true when the shim is active (i.e. running in the desktop shell).
 */
@OptIn(ExperimentalWasmJsInterop::class)
@JsFun(
    """() => {
    if (typeof window === 'undefined' || !window.__TAURI_INTERNALS__) return false;
    if (window.__MS_BRIDGE__) return true;
    window.__MS_BRIDGE__ = true;

    var ROUTES = [
        { prefix: '/api/',       target: 'https://api-bingewise.com',    strip: false },
        { prefix: '/lemmy/',     target: 'https://lemmy.world',          strip: true  },
        { prefix: '/bluesky/',   target: 'https://bsky.social',          strip: true  },
        { prefix: '/tmdb/',      target: 'https://api.themoviedb.org/3', strip: true  },
        { prefix: '/tastedive/', target: 'https://tastedive.com',        strip: true  },
        { prefix: '/buffer',     target: 'https://api.buffer.com',       strip: true  }
    ];
    var PROXIED_ORIGINS = ['https://api-bingewise.com', 'https://tastedive.com', 'https://api.buffer.com'];
    var DROP_HEADERS = ['content-encoding', 'content-length', 'transfer-encoding', 'connection', 'keep-alive', 'set-cookie'];

    function toBase64(bytes) {
        var chunk = 32768;
        var out = '';
        for (var i = 0; i < bytes.length; i += chunk) {
            out += String.fromCharCode.apply(null, bytes.subarray(i, i + chunk));
        }
        return btoa(out);
    }

    function fromBase64(b64) {
        var bin = atob(b64 || '');
        var out = new Uint8Array(bin.length);
        for (var i = 0; i < bin.length; i++) out[i] = bin.charCodeAt(i);
        return out;
    }

    // Ktor resolves relative request paths against the page before calling fetch, so the shim
    // sees an absolute URL on the shell's own origin: tauri://localhost/lemmy/... in a bundled
    // release, but http://127.0.0.1:1430/lemmy/... under `tauri dev`, which serves the frontend
    // from its own static server. Match whatever this page's origin actually is, otherwise the
    // request reaches that server and it answers with index.html (200 text/html).
    function shellPath(rawUrl) {
        if (rawUrl.charAt(0) === '/') return rawUrl;
        var parsed;
        try {
            parsed = new URL(rawUrl, location.href);
        } catch (e) {
            return null;
        }
        var isShellScheme = parsed.protocol === 'tauri:';
        var isShellHost = parsed.host === location.host;
        if (!isShellScheme && !isShellHost) return null;
        if (parsed.pathname.charAt(0) !== '/') return null;
        return parsed.pathname + parsed.search;
    }

    function routeFor(rawUrl) {
        var path = shellPath(rawUrl);
        if (path !== null) {
            for (var i = 0; i < ROUTES.length; i++) {
                var route = ROUTES[i];
                var slash = route.prefix.charAt(route.prefix.length - 1) === '/';
                var hit = slash
                    ? path.indexOf(route.prefix) === 0
                    : (path === route.prefix || path.indexOf(route.prefix + '/') === 0 || path.indexOf(route.prefix + '?') === 0);
                if (hit) {
                    if (!route.strip) return route.target + path;
                    // Strip the prefix but keep the leading slash of the remainder,
                    // matching the webpack rule "^/lemmy" -> "" (see build.gradle.kts).
                    var cut = slash ? route.prefix.length - 1 : route.prefix.length;
                    return route.target + path.substring(cut);
                }
            }
            return null;
        }
        for (var j = 0; j < PROXIED_ORIGINS.length; j++) {
            if (rawUrl.indexOf(PROXIED_ORIGINS[j]) === 0) return rawUrl;
        }
        return null;
    }

    function headerObject(source) {
        var out = {};
        if (!source) return out;
        if (typeof source.forEach === 'function') {
            source.forEach(function (value, name) { out[name] = value; });
        } else if (Array.isArray(source)) {
            for (var i = 0; i < source.length; i++) out[source[i][0]] = source[i][1];
        } else {
            for (var name in source) out[name] = source[name];
        }
        return out;
    }

    async function bodyToBase64(body) {
        if (body === null || body === undefined) return null;
        if (typeof body === 'string') return toBase64(new TextEncoder().encode(body));
        if (body instanceof ArrayBuffer) return toBase64(new Uint8Array(body));
        if (ArrayBuffer.isView(body)) return toBase64(new Uint8Array(body.buffer, body.byteOffset, body.byteLength));
        if (typeof body.arrayBuffer === 'function') return toBase64(new Uint8Array(await body.arrayBuffer()));
        return toBase64(new TextEncoder().encode(String(body)));
    }

    var originalFetch = window.fetch.bind(window);

    window.fetch = function (input, init) {
        var isRequest = typeof Request !== 'undefined' && input instanceof Request;
        var rawUrl = isRequest ? input.url : String(input);
        var target = routeFor(rawUrl);
        if (!target) return originalFetch(input, init);

        var method = String((init && init.method) || (isRequest ? input.method : 'GET') || 'GET').toUpperCase();
        var headerSource = (init && init.headers) || (isRequest ? input.headers : null);
        var bodySource = (init && init.body) ? init.body : null;

        return (async function () {
            var payload = {
                url: target,
                method: method,
                headers: headerObject(headerSource),
                bodyB64: await bodyToBase64(bodySource)
            };
            console.log('[tauri-bridge] ' + method + ' ' + target);
            var result = await window.__TAURI_INTERNALS__.invoke('proxy_http', { req: payload });
            var headers = {};
            var sourceHeaders = result.headers || {};
            for (var name in sourceHeaders) {
                if (DROP_HEADERS.indexOf(name.toLowerCase()) < 0) headers[name] = sourceHeaders[name];
            }
            var status = (result.status | 0);
            if (status < 100) status = 502;
            var nullBody = status === 204 || status === 205 || status === 304 || method === 'HEAD';
            return new Response(nullBody ? null : fromBase64(result.bodyB64), {
                status: status,
                headers: headers
            });
        })();
    };

    console.log('[tauri-bridge] fetch bridge active for ' + ROUTES.length + ' proxy routes');
    return true;
}"""
)
external fun installTauriBridge(): Boolean

// -- Rust log bridge (poll-based, mirroring saveViaDesktopShell's fire-and-
//    store-in-global pattern; invoke() returns a Promise with no direct
//    Kotlin await, so results land in window.__MS_RUST_LOGS__). ----------

@OptIn(ExperimentalWasmJsInterop::class)
@JsFun(
    """(limit) => {
    if (!window.__TAURI_INTERNALS__) return false;
    window.__MS_RUST_LOGS__ = null;
    window.__MS_RUST_LOGS_ERROR__ = null;
    window.__TAURI_INTERNALS__.invoke('get_logs', { limit: limit })
        .then(r => { window.__MS_RUST_LOGS__ = r; },
              e => { window.__MS_RUST_LOGS_ERROR__ = String(e); });
    return true;
}"""
)
external fun startFetchRustLogs(limit: Int): Boolean

@OptIn(ExperimentalWasmJsInterop::class)
@JsFun(
    """() => {
    if (!window.__TAURI_INTERNALS__) return false;
    window.__MS_RUST_LOGS__ = null;
    window.__MS_RUST_LOGS_ERROR__ = null;
    window.__TAURI_INTERNALS__.invoke('clear_logs')
        .then(r => { window.__MS_RUST_LOGS__ = r; },
              e => { window.__MS_RUST_LOGS_ERROR__ = String(e); });
    return true;
}"""
)
external fun startClearRustLogs(): Boolean

@OptIn(ExperimentalWasmJsInterop::class)
@JsFun("""() => window.__MS_RUST_LOGS__ || null""")
external fun rustLogsResult(): JsAny?

@OptIn(ExperimentalWasmJsInterop::class)
@JsFun("""() => window.__MS_RUST_LOGS_ERROR__ || null""")
external fun rustLogsError(): JsAny?

/** JS string-or-null global -> Kotlin String? (null JsAny stays null). */
internal fun JsAny?.asJsStringOrNull(): String? = (this as? JsString)?.toString()
