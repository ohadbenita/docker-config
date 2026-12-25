#!/bin/sh
set -eu
cd "$(dirname "$0")"
host=ohadbenita@192.168.1.77
ssh "$host" 'mkdir -p ~/stacks/go2rtc/config'
scp compose.yaml viewer.conf "$host:stacks/go2rtc/"
scp config/go2rtc.yaml "$host:stacks/go2rtc/config/"
ssh "$host" 'cd ~/stacks/go2rtc && docker compose config -q && docker compose pull && docker compose up -d --force-recreate --wait --wait-timeout 60 && docker compose ps'
