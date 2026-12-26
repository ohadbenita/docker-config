"""Beelink forced SSH command. No arbitrary host, port or shell arguments."""
import fcntl
import re
import os
import json
import urllib.request
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime
from http.client import HTTPException
import socket
import subprocess
import sys
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parent
OFF = ROOT / "state/expected-off"
MAC = bytes.fromhex("48210b5891f9")


def wake():
    packet = b"\xff" * 6 + MAC * 16
    with socket.socket(socket.AF_INET, socket.SOCK_DGRAM) as sock:
        sock.setsockopt(socket.SOL_SOCKET, socket.SO_BROADCAST, 1)
        for _ in range(3):
            sock.sendto(packet, ("192.168.1.255", 9))
            time.sleep(0.25)


def has_frame(path):
    with urllib.request.urlopen("http://192.168.1.77:1984/" + path, timeout=7) as r:
        return r.status == 200 and len(r.read(1024)) >= 1024


def online(action):
    try:
        with ThreadPoolExecutor(max_workers=3) as pool:
            if not all(pool.map(has_frame, ("health.mp4", "c920.mp4", "c920b.mp4"))):
                return False
        if action == "camera":
            return True
        with urllib.request.urlopen("http://192.168.1.77:1984/clips/status.json", timeout=4) as r:
            status = json.load(r)
        age = time.time() - datetime.fromisoformat(status["updated"]).timestamp()
        if not 0 <= age < 45:
            return False
        if action == "inference":
            return status["state"] == "printing" and isinstance(status["failure_score"], (int, float))
        return True
    except (OSError, HTTPException, KeyError, TypeError, ValueError):
        return False


def run(action):
    if action in ("camera", "observer", "inference"):
        return 0 if online(action) else 1
    if action == "wake":
        OFF.unlink(missing_ok=True)
        wake()
        return 0
    notice = re.fullmatch(r"(?:complete:[0-9]{10}:(?:auto|[0-9]{8}T[0-9]{6}Z(?:-partial)?):[a-zA-Z0-9+/=]{1,1024}"
                          r"|sent:[0-9]{8}T[0-9]{6}Z(?:-partial)?)", action)
    if not notice and action not in ("check", "idle", "outlet-off"):
        return 2
    if not notice and action != "check" and OFF.exists() and not online("camera"):
        print("already off")
        return 0
    result = subprocess.run([
        "/usr/bin/ssh", "-F", "/dev/null", "-o", "BatchMode=yes",
        "-o", "IdentitiesOnly=yes", "-o", "ConnectTimeout=5",
        "-o", "StrictHostKeyChecking=yes", "-o", f"UserKnownHostsFile={ROOT}/known_hosts",
        "-i", str(ROOT / "nuc_key"), "ohadbenita@192.168.1.77", action,
    ], timeout=15)
    if result.returncode == 0 and action in ("idle", "outlet-off"):
        OFF.touch()
    return result.returncode


if __name__ == "__main__":
    with (ROOT / "state/lock").open("a") as lock:
        fcntl.flock(lock, fcntl.LOCK_EX)
        sys.exit(run(os.getenv("SSH_ORIGINAL_COMMAND", "")))
