#!/bin/bash
set -euo pipefail
cd "$(dirname "$0")"
export AWS_REGION=us-east-1 AWS_PAGER=""
: "${EXPECTED_ACCOUNT:?Specify the intended personal AWS account}"
test "$(aws sts get-caller-identity --query Account --output text)" = "$EXPECTED_ACCOUNT"
ranges=$(curl -fsS https://api.uptimerobot.com/meta/ips | python3 -c '
import sys,json,ipaddress
nets = {ipaddress.ip_network(p["ip_prefix"])
        for p in json.load(sys.stdin)["prefixes"] if p["service"] == "checker" and "ip_prefix" in p}
if not nets or any(not n.is_global or n.prefixlen < 24 for n in nets):
    sys.exit("Invalid checker list")
print(",".join(sorted(map(str,nets))))')
tmp=$(mktemp)
trap 'rm -f "$tmp"' EXIT
# A REST API deployment snapshots its resource policy and methods.
hash=$( (cat stack.yaml; echo "$ranges") | shasum -a 256 | cut -c1-12)
sed "s/Release/Release$hash/g" stack.yaml > "$tmp"
aws cloudformation deploy --stack-name HomeFiberMonitor --template-file "$tmp" \
  --parameter-overrides Domain=status.benita.click Checkers="$ranges" \
  --capabilities CAPABILITY_NAMED_IAM --no-fail-on-empty-changeset "$@"
