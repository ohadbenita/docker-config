#!/bin/bash
# Run both ends inside disposable namespaces. No live routes or rules are edited.
set -euo pipefail
cd "$(dirname "$0")"
{ echo "set -eu"; echo "rules=\$(cat <<'RULES'"; cat guard.nft; cat <<'SCRIPT'
RULES
)
src=fiber-src-$$
dst=fiber-dst-$$
cleanup() {
  ip netns pids "$dst" | xargs -r kill || true
  ip netns del "$src"
  ip netns del "$dst"
}
ip netns add "$src"
ip netns add "$dst"
trap cleanup EXIT
ip link add sender netns "$src" type veth peer name gre1 netns "$dst"
ip -n "$src" addr add 192.0.2.1/30 dev sender
ip -n "$dst" addr add 192.0.2.2/30 dev gre1
ip -n "$src" link set sender up
ip -n "$dst" link set gre1 up
ip netns exec "$dst" nft -f - <<<"$rules"
ip netns exec "$dst" python3 -m http.server 443 --bind 192.0.2.2 >/dev/null 2>&1 &
sleep 1
probe() { ip netns exec "$src" curl -fs --noproxy '*' --max-time 2 http://192.0.2.2:443/ -o /dev/null; }
probe
ip netns exec "$dst" nft 'add element ip fiber_guard endpoints { 192.0.2.2 timeout 30s }'
if probe; then echo "Unexpected pass on backup"; exit 1; fi
ip netns exec "$dst" nft list table ip fiber_guard | grep -E 'packets [1-9][0-9]* .*drop'
ip netns exec "$dst" nft flush set ip fiber_guard endpoints
probe
echo 'Backup filter passed isolated pass/drop/pass test'
SCRIPT
} | /opt/stacks/uhg-vm/vmssh 'sudo -n bash -s'
