"""Kuma checks actual camera output except after a confirmed intentional shutdown."""
import time
import urllib.request
from concurrent.futures import ThreadPoolExecutor
from http.client import HTTPException
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

OFF = Path("/state/expected-off")
CAMERAS = (
    "http://192.168.1.77:1984/health.mp4",
    "http://192.168.1.77:1984/c920.mp4",
    "http://192.168.1.77:1984/c920b.mp4",
)


def probe(camera):
    try:
        with urllib.request.urlopen(camera, timeout=7) as response:
            if response.status != 200 or len(response.read(1024)) < 1024:
                return "bad frame"
    except (urllib.error.HTTPError, HTTPException):
        return "bad response"
    except OSError:
        return "unreachable"
    return None


def health():
    # Kuma allows ten seconds for the entire check, not per camera.
    with ThreadPoolExecutor(max_workers=len(CAMERAS)) as pool:
        errors = list(pool.map(probe, CAMERAS))
    if all(error == "unreachable" for error in errors) and OFF.exists():
        return 200, "expected offline"
    if None in errors:
        try:
            if time.time() - OFF.stat().st_mtime > 90:
                OFF.unlink(missing_ok=True)
        except FileNotFoundError:
            pass
    for index, error in enumerate(errors, 1):
        if error:
            return 503, f"camera {index} {error}"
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
