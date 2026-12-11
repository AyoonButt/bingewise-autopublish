"""
server.py — Phase 4 hosted engine API (stdlib http.server, no new deps).

Serves the shared run queue over HTTP so the Marketing Studio web build
(or any browser UI) can act as the control plane while the queue stays
server-side on the autopublish host:

  GET    /health                  -> {ok, queue_dir, stats}
  GET    /queue?status=&media_type=   -> [run, ...]
  POST   /queue                   {run...} -> run (201)
  GET    /queue/<run_id>          -> run
  PATCH  /queue/<run_id>          {scheduled_at?, caption?, platform?, status?} -> run
  POST   /queue/<run_id>/approve  -> run (draft -> queued)
  POST   /queue/<run_id>/schedule {scheduled_at} -> run
  POST   /queue/<run_id>/publish  ?provider=direct|buffer -> result
  POST   /source/reddit           {mode: community|anchored, subreddit?, query?, limit?, format?}
                                  -> {report..., queued_runs: [draft runs enqueued]}
  POST   /source/campaign         {slug, week_start?} -> {count, queued_runs: [week drafts enqueued]}
  GET/POST /lemmy/* /tmdb/* /bluesky/* /tastedive/* /buffer /api/* -> CORS proxy upstream

Auth: if ENGINE_API_TOKEN is set, requests need header
`X-Engine-Token: <token>` (or `Authorization: Bearer <token>`). Without a
token the server refuses to bind non-loopback hosts.

Optionally serves a static dir (the studio Wasm dist) at / — build it with
`./gradlew wasmJsBrowserDistribution` in web/ and pass
--static-dir composeApp/build/dist/wasmJs/productionExecutable.

Run:  python3 -m engine.server --host 127.0.0.1 --port 8790
"""

from __future__ import annotations

import json
import logging
import os
import urllib.error
import urllib.parse
import urllib.request
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

from .bridge import RunQueue, normalize_plan, queue_stats

log = logging.getLogger(__name__)

_LOOPBACK = {"127.0.0.1", "::1", "localhost"}
_PATCHABLE = ("scheduled_at", "caption", "platform", "deep_link")


# CORS proxy routes, mirroring the Tauri bridge (TauriBridge.wasmJs ROUTES) and
# the webpack dev-server proxies: (prefix, upstream base, strip_prefix). These
# let the studio run in a plain Chrome browser (served by this server) with the
# same API reach it has in the Rust shell, whose proxy_http does this job there.
_PROXY_ROUTES = [
    ("/api/", "https://api-bingewise.com", False),
    ("/lemmy/", "https://lemmy.world", True),
    ("/bluesky/", "https://bsky.social", True),
    ("/tmdb/", "https://api.themoviedb.org/3", True),
    ("/tastedive/", "https://tastedive.com", True),
    ("/buffer", "https://api.buffer.com", True),
]
_PROXY_SKIP_REQUEST_HEADERS = {"host", "content-length", "connection", "accept-encoding", "origin", "referer", "user-agent"}
_PROXY_SKIP_RESPONSE_HEADERS = {"connection", "transfer-encoding", "content-length", "content-encoding"}


def _proxy_target(path_with_query: str) -> tuple[str, str] | None:
    parsed = urllib.parse.urlparse(path_with_query)
    path = parsed.path
    for prefix, base, strip in _PROXY_ROUTES:
        if prefix.endswith("/"):
            if not path.startswith(prefix):
                continue
            suffix = path[len(prefix) - 1:] if strip else path
        else:
            if path != prefix and not path.startswith(prefix + "/"):
                continue
            suffix = path[len(prefix):] if strip else path
        target = base + suffix
        if parsed.query:
            target += "?" + parsed.query
        return target, prefix
    return None


def _proxy_fetch(url: str, method: str, data: bytes | None, headers: dict) -> tuple[int, dict, bytes]:
    """One upstream fetch; injectable in tests by patching this function."""
    req = urllib.request.Request(url, data=data, method=method, headers=headers)
    try:
        with urllib.request.urlopen(req, timeout=60) as resp:
            return resp.status, dict(resp.headers.items()), resp.read()
    except urllib.error.HTTPError as exc:
        return exc.code, dict(exc.headers.items()) if exc.headers else {}, exc.read()


def make_server(queue_dir: str, host: str = "127.0.0.1", port: int = 8790,
                token: str = "", static_dir: str | None = None, pipeline=None) -> ThreadingHTTPServer:
    token = token or os.getenv("ENGINE_API_TOKEN", "")
    if not token and host not in _LOOPBACK:
        raise ValueError(
            f"Refusing to bind {host} without ENGINE_API_TOKEN set "
            "(loopback bind or set a token first)"
        )
    queue = RunQueue(queue_dir)
    static_root = os.path.abspath(static_dir) if static_dir else None
    _pipeline_holder = [pipeline]  # reddit sourcing pipeline, lazy (injectable for tests)

    def _get_pipeline():
        if _pipeline_holder[0] is None:
            from slideshow.pipeline import MarketingPipeline

            try:
                from config import TMDB_API_KEY as _tmdb_key
            except Exception:
                _tmdb_key = os.getenv("TMDB_API_KEY", "")
            _pipeline_holder[0] = MarketingPipeline(tmdb_api_key=_tmdb_key or "")
        return _pipeline_holder[0]

    class Handler(BaseHTTPRequestHandler):
        server_version = "MarketingEngine/1.0"

        # -- helpers ------------------------------------------------------
        def _send_json(self, payload, status=200):
            body = json.dumps(payload, ensure_ascii=False).encode()
            self.send_response(status)
            self.send_header("Content-Type", "application/json")
            self.send_header("Content-Length", str(len(body)))
            self.end_headers()
            self.wfile.write(body)

        def _authorized(self) -> bool:
            if not token:
                return True
            given = self.headers.get("X-Engine-Token", "")
            auth = self.headers.get("Authorization", "")
            if auth.lower().startswith("bearer "):
                given = auth[7:].strip()
            return given == token

        def _read_json(self) -> dict:
            length = int(self.headers.get("Content-Length") or 0)
            raw = self.rfile.read(length) if length else b"{}"
            return json.loads(raw.decode() or "{}")

        def log_message(self, fmt, *args):  # route through logging, keep quiet in tests
            log.debug("%s - %s", self.address_string(), fmt % args)

        # -- routes -------------------------------------------------------
        def _proxy(self, method: str) -> bool:
            """Reverse-proxy one matching request upstream. True if handled."""
            target = _proxy_target(self.path)
            if target is None:
                return False
            url, prefix = target
            length = int(self.headers.get("Content-Length") or 0)
            data = self.rfile.read(length) if (length and method == "POST") else None
            headers = {k: v for k, v in self.headers.items()
                       if k.lower() not in _PROXY_SKIP_REQUEST_HEADERS}
            if prefix == "/tastedive/":
                # tastedive.com rejects non-browser-looking API calls (same
                # headers the Rust proxy_http sets).
                headers.update({
                    "Referer": "https://tastedive.com/read/api",
                    "Origin": "https://tastedive.com",
                    "Accept": "application/json, text/plain, */*",
                    "Cache-Control": "no-cache",
                })
            try:
                status, resp_headers, body = _proxy_fetch(url, method, data, headers)
            except Exception as exc:
                self._send_json({"error": f"proxy failed: {exc}"}, 502)
                return True
            self.send_response(status)
            for k, v in resp_headers.items():
                if k.lower() not in _PROXY_SKIP_RESPONSE_HEADERS:
                    self.send_header(k, v)
            self.send_header("Content-Length", str(len(body)))
            self.end_headers()
            self.wfile.write(body)
            return True

        def do_GET(self):
            parsed = urllib.parse.urlparse(self.path)
            path = parsed.path
            if not self._authorized():
                return self._send_json({"error": "unauthorized"}, 401)
            if self._proxy("GET"):
                return
            if path == "/health":
                return self._send_json({"ok": True, "queue_dir": queue_dir, "stats": queue_stats(queue)})
            if path == "/queue":
                qs = urllib.parse.parse_qs(parsed.query)
                runs = queue.list_runs(media_type=(qs.get("media_type") or [None])[0],
                                       status=(qs.get("status") or [None])[0])
                return self._send_json(runs)
            if path.startswith("/queue/"):
                run_id = urllib.parse.unquote(path[len("/queue/"):])
                try:
                    return self._send_json(queue.load(run_id))
                except FileNotFoundError:
                    return self._send_json({"error": f"run not found: {run_id}"}, 404)
            if static_root:
                return self._serve_static(path)
            return self._send_json({"error": f"not found: {path}"}, 404)

        def _serve_static(self, url_path: str):
            rel = urllib.parse.unquote(url_path).lstrip("/") or "index.html"
            target = os.path.abspath(os.path.join(static_root, rel))
            if not target.startswith(static_root) or not os.path.isfile(target):
                return self._send_json({"error": "not found"}, 404)
            ext = os.path.splitext(target)[1].lower()
            ctype = {".html": "text/html", ".js": "text/javascript", ".css": "text/css",
                     ".wasm": "application/wasm", ".png": "image/png", ".json": "application/json"}.get(ext, "application/octet-stream")
            with open(target, "rb") as fh:
                body = fh.read()
            self.send_response(200)
            self.send_header("Content-Type", ctype)
            self.send_header("Content-Length", str(len(body)))
            self.end_headers()
            self.wfile.write(body)

        def _reddit_source(self, body: dict):
            """POST /source/reddit — run reddit sourcing server-side (the browser
            cannot call Reddit/agent-reach directly) and enqueue draft runs.

            Body: {mode: "community"|"anchored", subreddit?, query?, limit?,
                   format?, deep_link?, enqueue? (default true)}
            Pipeline fetch failures fail soft inside the pipeline and come
            back as report.warnings with no queued runs (still HTTP 200).
            """
            mode = str(body.get("mode") or "community").strip()
            if mode not in ("community", "anchored"):
                return self._send_json({"error": "mode must be 'community' or 'anchored'"}, 400)
            try:
                limit = int(body.get("limit") or 12)
            except (TypeError, ValueError):
                return self._send_json({"error": "limit must be an integer"}, 400)
            limit = max(1, min(50, limit))
            from shared.post_format import PostFormat

            fmt_name = str(body.get("format") or "COUNTDOWN").upper()
            try:
                fmt = PostFormat[fmt_name]
            except KeyError:
                return self._send_json(
                    {"error": f"unknown format {fmt_name!r} (want one of {[f.name for f in PostFormat]})"}, 400)
            subreddit = str(body.get("subreddit") or "").strip().removeprefix("r/")
            query = str(body.get("query") or "")
            deep_link = body.get("deep_link") or None

            pipe = _get_pipeline()
            try:
                if mode == "community":
                    report = pipe.run_reddit_community(subreddit=subreddit, query=query, limit=limit)
                else:
                    report = pipe.run_reddit_anchored(subreddit=subreddit, query=query, limit=limit)
            except Exception as exc:
                return self._send_json({"error": str(exc)}, 502)

            queued = []
            if body.get("enqueue", True):
                from slideshow.runs import create_run

                for wl in report.watchlists:
                    saved = queue.enqueue(create_run(wl, fmt, deep_link=deep_link))
                    saved.pop("_queue_path", None)
                    queued.append(saved)
            payload = report.to_dict()
            payload["format"] = fmt.name
            payload["queued_runs"] = queued
            return self._send_json(payload, 201 if queued else 200)

        def _campaign_source(self, body: dict):
            """POST /source/campaign — enqueue one niche campaign week (dated
            slideshow + video draft runs) into the shared queue.

            Body: {slug: str (niche slug, required), week_start?: "YYYY-MM-DD"}
            """
            slug = str(body.get("slug") or "").strip()
            if not slug:
                return self._send_json({"error": "slug required"}, 400)
            start = None
            raw_start = str(body.get("week_start") or "").strip()
            if raw_start:
                from datetime import date

                try:
                    start = date.fromisoformat(raw_start)
                except ValueError:
                    return self._send_json(
                        {"error": f"week_start must be YYYY-MM-DD, got {raw_start!r}"}, 400)
            from .campaigns import enqueue_week

            try:
                runs = enqueue_week(queue, slug, start)
            except Exception as exc:
                return self._send_json({"error": str(exc)}, 502)
            queued = []
            for run in runs:
                saved = dict(run)
                saved.pop("_queue_path", None)
                queued.append(saved)
            return self._send_json(
                {"slug": slug, "count": len(queued), "queued_runs": queued},
                201 if queued else 200)

        def do_POST(self):
            parsed = urllib.parse.urlparse(self.path)
            path = parsed.path
            if not self._authorized():
                return self._send_json({"error": "unauthorized"}, 401)
            if self._proxy("POST"):
                return
            try:
                body = self._read_json()
            except (ValueError, UnicodeDecodeError):
                return self._send_json({"error": "invalid JSON body"}, 400)

            if path == "/queue":
                run = body.get("run") if isinstance(body.get("run"), dict) else body
                if not isinstance(run, dict):
                    return self._send_json({"error": "run object required"}, 400)
                saved = queue.enqueue(normalize_plan(dict(run)))
                saved.pop("_queue_path", None)
                return self._send_json(saved, 201)

            if path == "/source/reddit":
                return self._reddit_source(body)
            if path == "/source/campaign":
                return self._campaign_source(body)

            if not path.startswith("/queue/"):
                return self._send_json({"error": f"not found: {path}"}, 404)
            rest = urllib.parse.unquote(path[len("/queue/"):])
            run_id, _, action = rest.partition("/")
            try:
                if action == "approve":
                    return self._send_json(queue.approve(run_id))
                if action == "schedule":
                    return self._send_json(queue.schedule(run_id, body.get("scheduled_at")))
                if action == "publish":
                    from .publisher import publish_queued_run

                    qs = urllib.parse.parse_qs(parsed.query)
                    provider = (qs.get("provider") or ["direct"])[0]
                    run = queue.load(run_id)
                    result = publish_queued_run(run, queue=queue, provider=provider)
                    return self._send_json(result)
                return self._send_json({"error": f"unknown action: {action}"}, 404)
            except FileNotFoundError:
                return self._send_json({"error": f"run not found: {run_id}"}, 404)
            except ValueError as exc:
                return self._send_json({"error": str(exc)}, 409)
            except Exception as exc:
                return self._send_json({"error": str(exc)}, 502)

        def do_PATCH(self):
            path = urllib.parse.urlparse(self.path).path
            if not self._authorized():
                return self._send_json({"error": "unauthorized"}, 401)
            if not path.startswith("/queue/"):
                return self._send_json({"error": f"not found: {path}"}, 404)
            run_id = urllib.parse.unquote(path[len("/queue/"):])
            try:
                body = self._read_json()
            except (ValueError, UnicodeDecodeError):
                return self._send_json({"error": "invalid JSON body"}, 400)
            fields = {k: body[k] for k in _PATCHABLE if k in body}
            try:
                if "status" in body:
                    queue.set_status(run_id, body["status"], **fields)
                else:
                    queue.update(run_id, **fields)
                run = queue.load(run_id)
                run.pop("_queue_path", None)
                return self._send_json(run)
            except FileNotFoundError:
                return self._send_json({"error": f"run not found: {run_id}"}, 404)
            except ValueError as exc:
                return self._send_json({"error": str(exc)}, 409)

    server = ThreadingHTTPServer((host, port), Handler)
    server.queue = queue  # type: ignore[attr-defined]
    return server


def main(argv: list[str] | None = None) -> int:
    import argparse

    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--queue-dir", default=None)
    parser.add_argument("--host", default="127.0.0.1")
    parser.add_argument("--port", type=int, default=8790)
    parser.add_argument("--static-dir", default=None,
                        help="Serve the studio Wasm dist from this directory at /")
    args = parser.parse_args(argv)

    logging.basicConfig(level=logging.INFO, format="%(asctime)s [%(levelname)s] %(message)s")
    queue_dir = args.queue_dir
    if not queue_dir:
        try:
            from config import MARKETING_QUEUE_DIR

            queue_dir = MARKETING_QUEUE_DIR
        except Exception:
            queue_dir = os.getenv("MARKETING_QUEUE_DIR", "./marketing_out/queue")

    server = make_server(queue_dir, host=args.host, port=args.port, static_dir=args.static_dir)
    log.info("Marketing Engine API on http://%s:%s (queue=%s)", args.host, args.port, queue_dir)
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        log.info("Server stopped")
        server.shutdown()
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
