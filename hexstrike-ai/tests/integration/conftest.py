import json
import threading
from http.server import BaseHTTPRequestHandler, HTTPServer

import pytest


class LabHandler(BaseHTTPRequestHandler):
    def _send(self, status=200, body=b"", content_type="text/html", extra_headers=None):
        self.send_response(status)
        self.send_header("Content-Type", content_type)
        for key, value in (extra_headers or {}).items():
            self.send_header(key, value)
        self.end_headers()
        self.wfile.write(body)

    def do_GET(self):
        if self.path == "/browser-lab":
            body = (
                b"<html><head><title>Browser Lab</title>"
                b"<meta name=\"generator\" content=\"HexStrikeLab 1.0\">"
                b"<link rel=\"stylesheet\" href=\"/lab.css\">"
                b"</head><body>"
                b"<h1 id=\"title\">Browser Lab</h1>"
                b"<a href=\"/profile\">Profile</a>"
                b"<a href=\"/admin\">Admin</a>"
                b"<a href=\"/login?next=/home\">Sign in</a>"
                b"<form id=\"login\" action=\"/session\" method=\"post\">"
                b"<input name=\"user\" type=\"text\">"
                b"<input name=\"pass\" type=\"password\">"
                b"<button id=\"submit\" type=\"submit\">Sign in</button>"
                b"</form>"
                b"<div id=\"out\"></div>"
                b"<script>document.getElementById('out').innerHTML = location.hash;</script>"
                b"<script src=\"/lab.js\"></script>"
                b"</body></html>"
            )
            self._send(body=body)
            return
        if self.path == "/robots.txt":
            self._send(body=b"User-agent: *\nDisallow: /admin\n", content_type="text/plain")
            return
        if self.path == "/admin":
            self._send(body=b"<html><title>Admin</title>admin panel</html>")
            return
        origin = self.headers.get("Origin", "")
        headers = {
            "Server": "nginx/1.24.0",
            "X-Powered-By": "PHP/8.2.0",
            "Set-Cookie": "session=abc123; Path=/",
        }
        if origin:
            headers["Access-Control-Allow-Origin"] = origin
            headers["Access-Control-Allow-Credentials"] = "true"
        self._send(body=b"<html><title>HexStrike Lab</title>hello</html>", extra_headers=headers)

    def do_POST(self):
        if self.path == "/session":
            length = int(self.headers.get("Content-Length") or 0)
            self.rfile.read(length)
            self._send(status=200, body=b"<html><title>Signed in</title>ok</html>",
                       extra_headers={"Set-Cookie": "sid=labvalue; Path=/"})
            return
        if self.path == "/graphql":
            payload = json.dumps(
                {"data": {"__schema": {"types": [{"name": "Query", "kind": "OBJECT"}]}}}
            ).encode()
            self._send(body=payload, content_type="application/json")
            return
        self._send(status=404, body=b"not found", content_type="text/plain")

    def log_message(self, *args):
        return


@pytest.fixture(scope="session")
def lab_server():
    server = HTTPServer(("127.0.0.1", 0), LabHandler)
    thread = threading.Thread(target=server.serve_forever, daemon=True)
    thread.start()
    host, port = server.server_address
    yield f"http://{host}:{port}"
    server.shutdown()
    server.server_close()
