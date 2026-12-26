"""Restricted HA notices. Never use a printer filename as a path or command."""
import base64
import json
import os
import re
import sys
import time
from pathlib import Path

DATA = Path.home() / "stacks/go2rtc/data"
CLIP = r"[0-9]{8}T[0-9]{6}Z(?:-partial)?"


def save(path, value):
    tmp = path.with_suffix(f".{os.getpid()}.tmp")
    tmp.write_text(json.dumps(value))
    tmp.replace(path)


def receive(data, action):
    if re.fullmatch(rf"sent:{CLIP}", action):
        clip = action.split(":")[1]
        delivery = json.loads((data / "delivery.json").read_text())
        video = json.loads((data / "public/telegram.json").read_text())
        if clip != delivery["clip"] or clip != video["clip"]:
            return False
        save(data / "sent.json", delivery)
        return True

    match = re.fullmatch(rf"complete:([0-9]{{10}}):({CLIP}|auto):([a-zA-Z0-9+/=]{{1,1024}})", action)
    if not match:
        return False
    stamp, expected, encoded = match.groups()
    completed = int(stamp)
    if not -5 <= time.time() - completed <= 180:
        return False
    job = json.loads((data / "active.json").read_text())
    if (expected not in ("auto", job["id"]) or not re.fullmatch(CLIP, job["id"])
            or base64.b64decode(encoded, validate=True).decode() != job["filename"]
            or not -5 <= completed - job["sample"] <= 120):
        return False
    save(data / "completion.json", dict(clip=job["id"], completed=completed))
    return True


if __name__ == "__main__":
    try:
        ok = receive(DATA, sys.argv[1])
    except (OSError, KeyError, ValueError, TypeError):
        ok = False
    sys.exit(0 if ok else 1)
