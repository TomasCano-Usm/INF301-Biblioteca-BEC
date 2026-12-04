#!/usr/bin/env python3
"""Serve a built React SPA against a disposable local H2 gateway."""
import argparse
import http.client
from http.server import SimpleHTTPRequestHandler, ThreadingHTTPServer
import json
from pathlib import Path
import ssl
from urllib.parse import urlsplit


class FrontendHandler(SimpleHTTPRequestHandler):
    def log_message(self, _message, *args):
        # Request URLs can include activation links.
        pass

    def send_head(self):
        if self.is_api():
            self.proxy_api()
            return None
        path = Path(self.translate_path(self.path)).resolve()
        if not path.is_relative_to(self.directory):
            self.send_error(404)
            return None
        if not path.is_file():
            if urlsplit(self.path).path.startswith("/assets/") or path.suffix:
                self.send_error(404)
                return None
            self.path = "/index.html"
        return super().send_head()

    def do_POST(self):
        self.proxy_api()

    do_PUT = do_POST
    do_DELETE = do_POST

    def is_api(self):
        path = urlsplit(self.path).path
        return path == "/api" or path.startswith("/api/")

    def proxy_api(self):
        target = urlsplit(self.path)
        if target.scheme or target.netloc or not self.is_api():
            self.send_error(404)
            return
        try:
            length = int(self.headers.get("Content-Length", "0"))
        except ValueError:
            self.send_error(400)
            return
        if not 0 <= length <= 262144 or self.headers.get("Transfer-Encoding"):
            self.send_error(413)
            return
        body = self.rfile.read(length) if length else None
        headers = {
            name: self.headers[name]
            for name in ("Accept", "Authorization", "Content-Type", "Idempotency-Key", "X-Correlation-ID")
            if name in self.headers
        }
        conn = http.client.HTTPSConnection(
            "localhost", self.server.gateway_port, context=self.server.gateway_tls, timeout=15
        )
        try:
            conn.request(self.command, self.path, body, headers)
            response = conn.getresponse()
            content = response.read()
        except (OSError, http.client.HTTPException):
            self.send_error(502, "Local H2 gateway unavailable")
            return
        finally:
            conn.close()
        self.send_response(response.status)
        for name in ("Content-Type", "X-Correlation-ID", "Cache-Control"):
            value = response.getheader(name)
            if value is not None:
                self.send_header(name, value)
        self.send_header("Content-Length", str(len(content)))
        self.end_headers()
        if self.command != "HEAD":
            self.wfile.write(content)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--dist", type=Path, required=True)
    parser.add_argument("--runtime", type=Path, required=True)
    parser.add_argument("--port", type=int, required=True)
    args = parser.parse_args()
    dist = args.dist.resolve()
    if not (dist / "index.html").is_file():
        parser.error("--dist debe contener index.html del build de React")
    profile = json.loads((args.runtime / "profile.json").read_text())
    if profile["profile"] != "h2" or args.port == profile["ports"]["gateway"]:
        parser.error("se requiere un runtime H2 local y un puerto distinto del Gateway")
    setup = args.runtime / "setup"
    frontend_tls = ssl.SSLContext(ssl.PROTOCOL_TLS_SERVER)
    frontend_tls.load_cert_chain(setup / "gateway.crt", setup / "gateway.key")

    def handler(*server_args):
        return FrontendHandler(*server_args, directory=str(dist))

    with ThreadingHTTPServer(("127.0.0.1", args.port), handler) as server:
        server.gateway_port = profile["ports"]["gateway"]
        server.gateway_tls = ssl.create_default_context(cafile=str(setup / "ca.crt"))
        server.socket = frontend_tls.wrap_socket(server.socket, server_side=True)
        server.serve_forever()


if __name__ == "__main__":
    main()
