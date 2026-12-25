"""Kuma checks actual camera output except after a confirmed intentional shutdown."""
import time
import urllib.request
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

OFF = Path("/state/expected-off")
CAMERAS = ("http://192.168.1.77:1984/health.mp4", "http://192.168.1.77:1984/c920.mp4")


def health():
    for index, camera in enumerate(CAMERAS):
        try:
            with urllib.request.urlopen(camera, timeout=7) as response:
                if response.status != 200 or len(response.read(1024)) < 1024:
                    return 503, "bad frame"
        except OSError:
            if index == 0 and OFF.exists():
                return 200, "expected offline"
            return 503, f"camera {index + 1} unreachable"
        if OFF.exists() and time.time() - OFF.stat().st_mtime > 90:
            OFF.unlink(missing_ok=True)
    return 200, "camera online"


class Handler(BaseHTTPRequestHandler):
    def do_GET(self):
        status, message = health() if self.path == "/health" else (404, "not found")
        self.send_response(status)
        self.send_header("Content-Type", "text/plain")
        self.end_headers()
        self.wfile.write(message.encode())


if __name__ == "__main__":
    ThreadingHTTPServer(("0.0.0.0", 9186), Handler).serve_forever()
