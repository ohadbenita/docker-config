#!/bin/bash
# Run from the workstation with the beelink SSH alias configured.
set -euo pipefail
cd "$(dirname "$0")"
{
  cat <<'SCRIPT'
set -euo pipefail
command -v socat
python3 - <<'PY'
import ipaddress, json, pathlib, subprocess
info = json.loads(subprocess.check_output(["ip","-j","-4","addr","show","ens5"]))
addr, = info[0]["addr_info"]
lan = ipaddress.ip_interface(f"{addr['local']}/{addr['prefixlen']}")
assert lan.network.is_private and lan.network.prefixlen == 24
assert json.loads(pathlib.Path("/etc/uhg/config.json").read_text())["web_password_hash"]
pathlib.Path("/etc/uhg-lan.env").write_text(f"LAN_IP={lan.ip}\nLAN_CIDR={lan.network}\n")
PY
source /etc/uhg-lan.env
test "$(curl -sS -o /dev/null -w '%{http_code}' --interface "$LAN_IP" http://127.0.0.1:8088/api/status)" = 401
cat > /etc/systemd/system/uhg-lan.service <<'UNIT'
SCRIPT
  cat uhg-lan.service
  cat <<'SCRIPT'
UNIT
systemd-analyze verify /etc/systemd/system/uhg-lan.service
systemctl daemon-reload
systemctl enable uhg-lan.service
systemctl restart uhg-lan.service
sleep 1
systemctl is-active uhg-lan.service
ss -ltn | grep -F "$LAN_IP%ens5:8088"
SCRIPT
} | ssh beelink "cd /opt/stacks/uhg-vm && ./vmssh 'sudo -n bash -s'"
