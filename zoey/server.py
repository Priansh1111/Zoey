"""Serves Zoey's window, to this laptop only.

Any web page you visit could try to send commands to a local server, so every
request needs a secret that only Zoey's own window is given.
"""

import hmac
import json
import queue
import secrets
import threading
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import parse_qs, urlparse

UI = Path(__file__).with_name("ui")
TYPES = {
    ".html": "text/html; charset=utf-8", ".js": "text/javascript; charset=utf-8",
    ".css": "text/css; charset=utf-8", ".svg": "image/svg+xml", ".txt": "text/plain",
}


class QuietServer(ThreadingHTTPServer):
    daemon_threads = True

    def handle_error(self, request, client_address):
        pass  # Windows closing mid-request are normal, not worth a traceback.


class Server:
    """`actions` maps names such as "command" to functions that take the request data."""

    def __init__(self, port, actions):
        self.token = secrets.token_urlsafe(24)
        self.actions = actions
        self.listeners = []
        self.lock = threading.Lock()
        self.latest = {}  # Sent to a window that opens or reconnects.
        try:
            self.http = QuietServer(("127.0.0.1", port), self._handler())
        except OSError:
            self.http = QuietServer(("127.0.0.1", 0), self._handler())
        self.hosts = {f"127.0.0.1:{self.http.server_port}", f"localhost:{self.http.server_port}"}

    @property
    def address(self):
        return f"http://127.0.0.1:{self.http.server_port}/#{self.token}"

    def start(self):
        threading.Thread(target=self.http.serve_forever, daemon=True, name="server").start()

    def send(self, event, **details):
        message = {"event": event, **details}
        with self.lock:
            if event != "level":
                self.latest[event] = message
            for listener in self.listeners:
                if event != "level" or listener.qsize() < 20:  # Drop levels, never words.
                    listener.put(message)

    def _handler(server):
        class Handler(BaseHTTPRequestHandler):
            protocol_version = "HTTP/1.1"

            def log_message(self, *_):
                pass

            def allowed(self, token):
                return self.headers.get("Host") in server.hosts and hmac.compare_digest(
                    (token or "").encode(), server.token.encode()
                )

            def reply(self, status, body=b"", kind="application/json"):
                self.send_response(status)
                self.send_header("Content-Type", kind)
                self.send_header("Content-Length", str(len(body)))
                self.send_header("X-Content-Type-Options", "nosniff")
                self.send_header("Cache-Control", "no-cache")
                self.end_headers()
                self.wfile.write(body)

            def do_GET(self):
                url = urlparse(self.path)
                if url.path == "/events":
                    if not self.allowed(parse_qs(url.query).get("token", [""])[0]):
                        return self.reply(403)
                    return self.stream()
                path = (UI / (url.path.lstrip("/") or "index.html")).resolve()
                if self.headers.get("Host") not in server.hosts or UI.resolve() not in path.parents:
                    return self.reply(403)
                if not path.is_file() or path.suffix not in TYPES:
                    return self.reply(404)
                self.reply(200, path.read_bytes(), TYPES[path.suffix])

            def do_POST(self):
                length = min(int(self.headers.get("Content-Length") or 0), 100_000)
                body = self.rfile.read(length)
                if not self.allowed(self.headers.get("X-Zoey-Token")):
                    return self.reply(403)
                action = server.actions.get(urlparse(self.path).path.strip("/"))
                if not action:
                    return self.reply(404)
                try:
                    data = json.loads(body or b"{}")
                except json.JSONDecodeError:
                    return self.reply(400)
                self.reply(200, json.dumps(action(data) or {}).encode())

            def stream(self):
                self.send_response(200)
                self.send_header("Content-Type", "text/event-stream")
                self.send_header("Cache-Control", "no-cache")
                self.send_header("Connection", "close")
                self.end_headers()
                events = queue.Queue()
                with server.lock:
                    for message in server.latest.values():
                        events.put(message)
                    server.listeners.append(events)
                try:
                    while True:
                        try:
                            data = json.dumps(events.get(timeout=15))
                            self.wfile.write(f"data: {data}\n\n".encode())
                        except queue.Empty:
                            self.wfile.write(b": still here\n\n")
                        self.wfile.flush()
                except OSError:
                    pass
                finally:
                    with server.lock:
                        server.listeners.remove(events)
                    self.close_connection = True

        return Handler
