"""HTTP server: serves the dashboard + the JSON API. Stdlib only."""
from __future__ import annotations

import json
import mimetypes
import os
import socket
import threading
import urllib.parse
import webbrowser
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

from . import api, paths

INDEX = paths.WEB_DIR / "index.html"


class Handler(BaseHTTPRequestHandler):
    server_version = "BrandDeskAI"
    protocol_version = "HTTP/1.1"

    def log_message(self, fmt, *args):  # quieter console
        pass

    # -- helpers ----------------------------------------------------------- #
    def _send(self, status: int, body: bytes, ctype: str = "application/json",
              extra: dict | None = None) -> None:
        self.send_response(status)
        self.send_header("Content-Type", ctype)
        self.send_header("Content-Length", str(len(body)))
        self.send_header("Cache-Control", "no-store")
        for k, v in (extra or {}).items():
            self.send_header(k, v)
        self.end_headers()
        try:
            self.wfile.write(body)
        except Exception:
            pass

    def _json(self, status: int, payload) -> None:
        self._send(status, json.dumps(payload, ensure_ascii=False,
                                      default=str).encode("utf-8"))

    def _body(self) -> dict:
        try:
            n = int(self.headers.get("Content-Length") or 0)
        except Exception:
            n = 0
        if n <= 0:
            return {}
        raw = self.rfile.read(n)
        try:
            return json.loads(raw.decode("utf-8", "replace"))
        except Exception:
            return {}

    def _query(self, qs: str) -> dict:
        parsed = urllib.parse.urlparse(qs)
        return {k: v[-1] for k, v in urllib.parse.parse_qs(parsed.query).items()}

    # -- routes ------------------------------------------------------------ #
    def do_GET(self):
        parsed = urllib.parse.urlparse(self.path)
        path = parsed.path
        if path.startswith("/api/"):
            q = self._query(self.path)
            status, payload = api.dispatch("GET", path, q, {})
            return self._json(status, payload)
        return self._static(path)

    def do_POST(self):
        parsed = urllib.parse.urlparse(self.path)
        q = self._query(self.path)
        body = self._body()
        status, payload = api.dispatch("POST", parsed.path, q, body)
        return self._json(status, payload)

    def do_PATCH(self):
        parsed = urllib.parse.urlparse(self.path)
        status, payload = api.dispatch("PATCH", parsed.path, self._query(self.path),
                                       self._body())
        return self._json(status, payload)

    def do_DELETE(self):
        parsed = urllib.parse.urlparse(self.path)
        status, payload = api.dispatch("DELETE", parsed.path, self._query(self.path),
                                       self._body())
        return self._json(status, payload)

    def _static(self, path: str):
        if path in ("/", "/index.html"):
            file = INDEX
        else:
            rel = path.lstrip("/").replace("..", "")
            file = paths.WEB_DIR / rel
            if not file.exists():
                return self._send(404, b"not found", "text/plain")
        try:
            data = file.read_bytes()
        except Exception:
            return self._send(404, b"not found", "text/plain")
        ctype = mimetypes.guess_type(str(file))[0] or "application/octet-stream"
        if file.suffix == ".html":
            ctype = "text/html; charset=utf-8"
        return self._send(200, data, ctype)


def _free_port(preferred: int = 8765) -> int:
    for port in (preferred, preferred + 1, preferred + 2, 0):
        try:
            with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as s:
                s.bind(("127.0.0.1", port))
                return s.getsockname()[1]
        except OSError:
            continue
    return 0


def serve(host: str = "127.0.0.1", port: int | None = None, open_browser: bool = True):
    from . import store
    port = port or _free_port()
    httpd = ThreadingHTTPServer((host, port), Handler)
    httpd.daemon_threads = True
    url = f"http://{host}:{port}/"
    store.log_activity("system", f"BrandDesk AI started on {url}")
    print("\n" + "=" * 66)
    print("  BrandDesk AI  -  multi-agent brand & social media manager")
    print("=" * 66)
    print(f"  Dashboard : {url}")
    print(f"  API       : {url}api/state")
    print("  Stop      : Ctrl+C")
    print("=" * 66 + "\n")
    if open_browser:
        threading.Timer(0.8, lambda: webbrowser.open(url)).start()
    try:
        httpd.serve_forever()
    except KeyboardInterrupt:
        print("\nshutting down...")
    finally:
        httpd.server_close()
    return httpd
