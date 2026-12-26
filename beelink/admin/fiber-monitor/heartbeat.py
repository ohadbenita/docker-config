#!/usr/bin/python3
"""Publish one signed, IPv4-only metric while its destination is blocked on backup."""
import ipaddress
import json
import pathlib
import socket
import subprocess
import sys
import time

ROOT = pathlib.Path(__file__).resolve().parent
HOST = "monitoring.us-east-1.amazonaws.com"
VMSSH = "/opt/stacks/uhg-vm/vmssh"
KEY = ROOT / ".publisher.json"
BODY = ("Action=PutMetricData&Version=2010-08-01&Namespace=HomeNetwork%2FFiber"
        "&MetricData.member.1.MetricName=FiberHeartbeat&MetricData.member.1.Value=1"
        "&MetricData.member.1.Unit=Count")


def guard(address):
    ip = ipaddress.IPv4Address(address)
    if not ip.is_global:
        raise ValueError("Unexpected CloudWatch address")
    rules = (ROOT / "guard.nft").read_text()
    rules += f"\nadd element ip fiber_guard endpoints {{ {ip} timeout 30s }}\n"
    # One atomic update, reinstalled after any guest restart. Fail closed.
    subprocess.run([VMSSH, "sudo -n nft -f -"], input=rules, text=True,
                   timeout=9, check=True)


def publish(address):
    cred = json.loads(KEY.read_text())
    # Keep credentials out of argv, logs, and the guest.
    config = 'user = "{}:{}"\n'.format(cred["AccessKeyId"], cred["SecretAccessKey"])
    result = subprocess.run([
        "curl", "-q", "-4", "--silent", "--show-error", "--fail",
        "--max-time", "10", "--connect-timeout", "5", "--noproxy", "*",
        "--interface", "if!enp171s0", "--resolve", f"{HOST}:443:{address}",
        "--aws-sigv4", "aws:amz:us-east-1:monitoring", "--config", "-",
        "--data", BODY, f"https://{HOST}/",
    ], input=config, text=True, stdout=subprocess.PIPE, timeout=12, check=True)
    if "PutMetricDataResponse" not in result.stdout:
        raise RuntimeError("Unexpected CloudWatch response")


def main():
    address = socket.getaddrinfo(HOST, 443, socket.AF_INET, socket.SOCK_STREAM)[0][4][0]
    start = time.monotonic()
    guard(address)
    if time.monotonic() - start > 10:
        raise TimeoutError("Stale guard")
    try:
        publish(address)
    finally:
        # On failure the kernel timeout also guarantees cleanup.
        subprocess.run([VMSSH, "sudo -n nft flush set ip fiber_guard endpoints"],
                       timeout=8, check=True, stdin=subprocess.DEVNULL)


if __name__ == "__main__":
    try:
        main()
    except Exception as error:
        print("Heartbeat failed:", type(error).__name__, file=sys.stderr)
        sys.exit(1)
