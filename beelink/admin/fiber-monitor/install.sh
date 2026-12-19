#!/bin/bash
set -euo pipefail
cd "$(dirname "$0")"
export AWS_REGION=us-east-1 AWS_PAGER=""
: "${EXPECTED_ACCOUNT:?Specify the intended personal AWS account}"
test "$(aws sts get-caller-identity --query Account --output text)" = "$EXPECTED_ACCOUNT"
user=$(aws cloudformation describe-stacks --stack-name HomeFiberMonitor \
    --query 'Stacks[0].Outputs[?OutputKey==`Publisher`].OutputValue' --output text)
test -n "$user" && test "$user" != None || exit 1
dest=/opt/stacks/admin/fiber-monitor
ssh beelink "umask 077; mkdir -p $dest; test -x /opt/stacks/uhg-vm/vmssh"
scp -q heartbeat.py guard.nft monitor.cron test_guard.sh beelink:"$dest/"
if ! ssh beelink "test -s $dest/.publisher.json"; then
  test "$(aws iam list-access-keys --user-name "$user" --query 'length(AccessKeyMetadata)' --output text)" = 0 || { echo 'Existing key found. Reconcile before provisioning.'; exit 1; }
  aws iam create-access-key --user-name "$user" --query 'AccessKey.{AccessKeyId:AccessKeyId,SecretAccessKey:SecretAccessKey}' --output json |
    ssh beelink "set -eu; cd $dest; umask 077; cat >.key.tmp; python3 -m json.tool .key.tmp >/dev/null; mv .key.tmp .publisher.json"
fi
ssh beelink "cd $dest && bash -s" <<'REMOTE'
set -euo pipefail
umask 077
bash test_guard.sh
for delay in 0 5 10; do
  sleep "$delay"
  if flock -n .lock python3 heartbeat.py; then break; fi
  if [ "$delay" = 10 ]; then exit 1; fi
done
tmp=$(mktemp)
trap 'rm -f "$tmp"' EXIT
crontab -l > "$tmp"
if ! grep -Fqx -f monitor.cron "$tmp"; then
  if grep -q 'fiber-monitor/heartbeat.py' "$tmp"; then echo 'Conflicting cron job'; exit 1; fi
  cat monitor.cron >> "$tmp"
  crontab "$tmp"
fi
crontab -l | grep -Fxf monitor.cron
REMOTE
