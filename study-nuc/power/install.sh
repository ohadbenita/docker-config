#!/bin/sh
# Run locally on study-nuc as root. Leaves automatic shutdown disarmed.
set -eu
cd "$(dirname "$0")"
test "$(id -u)" = 0
test "$(cat /sys/class/net/enp86s0/address)" = 48:21:0b:58:91:f9
command -v ethtool >/dev/null || apt-get install -y ethtool
ethtool -s enp86s0 wol g
nmcli connection modify 'Wired connection 1' 802-3-ethernet.wake-on-lan magic
install -o root -g root -m 755 guard.py /usr/local/sbin/study-nuc-guard
tmp=$(mktemp)
trap 'rm -f "$tmp"' EXIT
echo 'ohadbenita ALL=(root) NOPASSWD: /usr/local/sbin/study-nuc-guard idle, /usr/local/sbin/study-nuc-guard outlet-off' > "$tmp"
visudo -cf "$tmp"
install -o root -g root -m 440 "$tmp" /etc/sudoers.d/study-nuc-power
ethtool enp86s0 | grep Wake-on
