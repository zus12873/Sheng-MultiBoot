"""Serve the touch application on an ephemeral IPv4 loopback port."""
from __future__ import annotations

from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
import json
from pathlib import Path
import secrets

from .controller import failure, fields
from .gpt import BLOCK, Invalid, require

WEB = Path(__file__).resolve().parent.parent / "web"
ASSETS = {
    "/": ("index.html", "text/html; charset=utf-8"),
    "/style.css": ("style.css", "text/css; charset=utf-8"),
    "/app.js": ("app.js", "text/javascript; charset=utf-8"),
    "/artwork/avatar.jpg": ("artwork/avatar.jpg", "image/jpeg"),
    "/artwork/wallpaper.jpg": ("artwork/wallpaper.jpg", "image/jpeg"),
}
SESSION_HEADER = "X-Sheng-Session"


def _unique(pairs):
    result = dict(pairs)
    require(len(result) == len(pairs), "请求含重复字段")
    return result


class Handler(BaseHTTPRequestHandler):
    server_version = "Sheng"
    sys_version = ""
    timeout = 8

    def log_message(self, *args):
        pass

    def _reply(self, code, data, mime="application/json; charset=utf-8"):
        raw = data if isinstance(data, bytes) else json.dumps(data, ensure_ascii=False).encode()
        try:
            self.send_response(code)
            self.send_header("Content-Type", mime)
            self.send_header("Content-Length", str(len(raw)))
            self.send_header("Cache-Control", "no-store")
            self.send_header("Referrer-Policy", "no-referrer")
            self.send_header("X-Frame-Options", "DENY")
            self.send_header("X-Content-Type-Options", "nosniff")
            self.send_header("Content-Security-Policy", "default-src 'none'; frame-ancestors 'none'; "
                             "base-uri 'none'; form-action 'none'; img-src 'self' data:; "
                             "style-src 'self'; script-src 'self'; connect-src 'self'")
            self.end_headers()
            self.wfile.write(raw)
        except (BrokenPipeError, ConnectionResetError, TimeoutError):
            pass

    def _single(self, name, value):
        return self.headers.get_all(name) == [value]

    def do_GET(self):
        if not self._single("Host", self.server.host) or self.path not in ASSETS:
            return self._reply(404, {})
        file, mime = ASSETS[self.path]
        return self._reply(200, self.server.assets[file], mime)

    def do_POST(self):
        geometry = self.path == "/api/geometry"
        content_type = "application/octet-stream" if geometry else "application/json"
        if (not self.path.startswith("/api/") or not self._single("Host", self.server.host)
                or not self._single("Origin", self.server.origin)
                or not self._single("Content-Type", content_type)
                or not self._single(SESSION_HEADER, self.server.token)
                or self.headers.get("Transfer-Encoding") is not None):
            return self._reply(403, {"error": "该会话已失效，请从电脑重新打开"})
        action = self.path[len("/api/"):]
        try:
            sizes = self.headers.get_all("Content-Length") or []
            require(len(sizes) == 1 and sizes[0].isascii() and sizes[0].isdecimal() and
                    len(sizes[0]) <= 5, "请求长度无效")
            length = int(sizes[0])
            require((length == 11 * BLOCK) if geometry else (0 < length <= 8192), "请求长度无效")
            raw = self.rfile.read(length)
            require(len(raw) == length, "请求不完整")
            if geometry:
                sources = self.headers.get_all("X-Sheng-Stock") or []
                require(len(sources) == 1, "缺少模拟盘标识")
                body = dict(source=sources[0], data=raw)
            else:
                body = json.loads(raw.decode(), object_pairs_hook=_unique)
            app = self.server.controller
            if action == "exit":
                fields(body)
                with app.lock:
                    require(not app.busy, "请先暂停当前演练")
                    app.close()
                self._reply(200, {"closed": True})
                self.server.shutdown()
                return
            result = app.request(action, body)
            if action == "status":
                result["usb"] = self.server.usb
            self._reply(200, result)
        except Invalid as e:
            self._reply(409, {"error": str(e)})
        except (ValueError, RecursionError, TypeError):
            self._reply(400, {"error": "请求格式无效"})
        except OSError as e:
            self._reply(500, {"error": failure(e)})


class TouchServer(ThreadingHTTPServer):
    """No local directory listing, path arguments, external requests or shell API."""
    daemon_threads = False
    allow_reuse_address = False

    def __init__(self, controller, *, usb=False):
        self.assets = {path: (WEB / path).read_bytes() for path, _ in ASSETS.values()}
        self.controller = controller
        self.usb = usb
        self.token = secrets.token_hex(24)
        super().__init__(("127.0.0.1", 0), Handler)
        self.host = f"127.0.0.1:{self.server_port}"
        self.origin = "http://" + self.host
        self.url = self.origin + "/#" + self.token
