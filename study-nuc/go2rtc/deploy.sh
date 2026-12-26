#!/bin/sh
set -eu
cd "$(dirname "$0")"
host=ohadbenita@192.168.1.77
ssh "$host" 'mkdir -p ~/stacks/go2rtc/config ~/stacks/go2rtc/data/public'
scp recover-usb.sh compose.yaml viewer.conf nginx.conf print.html "$host:stacks/go2rtc/"
scp -r observer c920 "$host:stacks/go2rtc/"
scp config/go2rtc.yaml config/c920b.yaml "$host:stacks/go2rtc/config/"
ssh "$host" 'cd ~/stacks/go2rtc && docker compose config -q && docker compose pull go2rtc viewer && docker compose build observer c920 c920b && docker compose up -d --force-recreate --wait --wait-timeout 60 && docker compose ps'
