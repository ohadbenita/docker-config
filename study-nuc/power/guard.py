#!/usr/bin/python3 -I
"""Run on the NUC. Recheck locally just before committing to power off."""
import json
import subprocess
import sys
import time
import urllib.request
from datetime import datetime
from pathlib import Path

DATA = Path("/home/ohadbenita/stacks/go2rtc/data")
URL = "http://creality.home.arpa:7125/printer/objects/query?print_stats"
IDLE = {"standby", "complete", "cancelled"}


def ready(data, printer_off=False):
    if (data / "active.json").exists() or any(data.glob("*.tmp.mp4")):
        return False
    delivery = data / "delivery.json"
    recent = False
    if delivery.exists():
        job = json.loads(delivery.read_text())
        sent = data / "sent.json"
        if not sent.exists() or json.loads(sent.read_text()) != job:
            return False
        recent = 0 <= time.time() - job["completed"] <= 1800
    try:
        with urllib.request.urlopen(URL, timeout=4) as reply:
            state = json.load(reply)["result"]["status"]["print_stats"]["state"]
    except OSError:
        # HA counted down from completion. Require its matching Telegram
        # acknowledgement when the outlet is still on.
        return (printer_off or recent) and not (data / "active.json").exists()
    if state not in IDLE:
        return False
    report = json.loads((data / "public/status.json").read_text())
    age = time.time() - datetime.fromisoformat(report["updated"]).timestamp()
    return (0 <= age < 45 and report["state"] in IDLE
            and not (data / "active.json").exists())


def main(action):
    if action not in ("check", "idle", "outlet-off"):
        return 2
    if not DATA.is_dir() or not (DATA / "public").is_dir():
        return 1
    if not ready(DATA, action == "outlet-off"):
        print("busy")
        return 1
    if action == "check":
        print("idle")
        return 0
    if not Path("/etc/study-nuc-power-enabled").is_file():
        print("disarmed")
        return 1
    if Path("/sys/class/net/enp86s0/carrier").read_text().strip() != "1":
        return 1
    wol = subprocess.check_output(["/usr/sbin/ethtool", "enp86s0"], text=True)
    if "Wake-on: g" not in map(str.strip, wol.splitlines()):
        return 1
    # Let SSH deliver success and the relay mark the expected outage before
    # systemd tears down SSH. Never infer success from a transport failure.
    return subprocess.call([
        "/usr/bin/systemd-run", "--quiet", "--collect",
        "--unit=study-nuc-poweroff", "--on-active=5s",
        "--timer-property=AccuracySec=100ms",
        "/usr/bin/systemctl", "poweroff", "--no-block",
    ])


if __name__ == "__main__":
    sys.exit(main(sys.argv[1] if len(sys.argv) == 2 else ""))
