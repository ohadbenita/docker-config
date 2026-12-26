# Study NUC automatic power

The [Home Assistant package](https://github.com/ohadbenita/homeassistant/pull/164) controls the camera host. Both helpers start off on first install. The power flow never operates the printer switch. Keep the Ethernet cable connected. The Intel I226-V at MAC 48:21:0b:58:91:f9 carries camera traffic and receives wired wake packets. UniFi reserves 192.168.1.77 for Ethernet on Study USW Flex port 3. Debian also pins 192.168.1.77/24 on Wired connection 1 with gateway and DNS 192.168.1.1 and metric 100. If moving the host, update both the reservation and the NetworkManager profile.

Wi-Fi stays connected via DHCP with metric 600 for backup SSH. Look up client b0:dc:ef:9d:8b:86 in UniFi for its latest address. It was 192.168.1.254 during commissioning. To verify the same SSH host key use `ssh -o HostKeyAlias=192.168.1.77 ohadbenita@192.168.1.254` with the current lease. The camera endpoint stays bound to the wired address. Losing Ethernet prevents wake from shutdown and the local guard refuses shutdown without wired carrier.

## Normal operation

- Turn on **Study NUC automatic power** after commissioning. When the printer outlet turns on or Moonraker reports printing or paused, Home Assistant asks the Beelink for three local broadcast packets. It checks for video after 30 seconds, requires fresh observer data with the printer on and checks for a score while printing. Four unsuccessful attempts produce a Telegram alert.
- **Keep study NUC awake** wakes the host on demand and cancels pending shutdown. Turn it on before maintenance or viewing recordings between jobs. Stored video is only accessible while the NUC is on.
- A complete, cancelled or standby state starts a 10-minute countdown. A new state, switch or override change restarts evaluation. A disconnect on its own preserves a running countdown. Without a recent completed and delivered job, an unreachable printer qualifies only with the outlet off. Reloading HA automations cancels running timers.
- The NUC refuses shutdown if there is an active job file or scratch MP4, a busy printer, stale or non-idle observer data, missing Ethernet carrier or missing wired magic-packet support. When Moonraker is unreachable the guard requires the outlet off or a matching delivery receipt for a print completed within 30 minutes. Unfinished archives still block power-off. Inspect the observer logs if the printer lost power before finalization.
- After the guard passes, systemd schedules power-off five seconds later. The Beelink records the expected outage only after SSH confirms scheduling. Immediate shutdown previously closed SSH with status 255 before the relay could record the outage. Never treat an SSH disconnect as success. Uptime Kuma monitor 57 checks the camera via the private Docker endpoint `http://study-nuc-availability:9186/health`. A wake request clears the marker immediately. Any healthy camera more than 90 seconds after shutdown clears it on manual boots. Intentional downtime counts as healthy in Kuma. Inspect the marker at `/opt/stacks/study-nuc-power/state/expected-off` if troubleshooting.

## Completion and delivery

HA sends a restricted `complete` notice with the completion timestamp, optional clip ID and Base64 filename through Beelink. Only the NUC user writes these notices. The observer may finalize offline only when the active job matches, the notice arrived within three minutes and the last sample was within two minutes of completion. A timeout alone leaves the job intact. A live printing or paused state takes precedence.

The observer writes `data/delivery.json` before clearing the active job. HA checks the compressed clip, waits for a Telegram message ID and sends `sent` with that clip ID. The NUC checks the published metadata before writing `data/sent.json`. The guard blocks even an outlet-off request while delivery is pending. The next active job invalidates the previous offline permission. Neither message changes the Kuma marker.

If video processing or delivery fails, inspect the observer logs, HA automation trace and both JSON files. Keep the archive. After confirming delivery manually, repeat only the matching receipt through the restricted command. Never fabricate completion from a network timeout.

## Install or recover

1. Deploy `relay.py`, `compose.yaml` and `health.py` to `/opt/stacks/study-nuc-power` on the Beelink. Create the directory and its `state` subdirectory with mode 700 owned by UID 1000. Run `docker compose up -d --wait` there after the admin network exists. The availability service joins admin_default without publishing a host port.
2. Copy `completion.py`, `guard.py`, `install.sh` and `nuc-command.sh` to `~/stacks/study-nuc-power` on the NUC. Preserve executable permissions. Use the existing ohadbenita account on both hosts.
3. Generate separate Ed25519 keys with `ssh-keygen -t ed25519` at `/config/.storage/study-nuc-power/relay_key` on HA and `/opt/stacks/study-nuc-power/nuc_key` on the Beelink. Use private directories and mode 600 keys. Keep keys out of Git. Pin each destination's verified Ed25519 public host key in a sibling `known_hosts` file using its IP and public key. The destinations are 192.168.1.167 and 192.168.1.77 respectively.
4. Prefix the HA public key on the Beelink and the Beelink public key on the NUC in their respective authorized_keys files with these restrictions in order. Each line below takes one public key after the closing quote.

```text
restrict,from="172.16.0.9",command="/usr/bin/python3 -I /opt/stacks/study-nuc-power/relay.py"
restrict,from="192.168.1.167",command="/home/ohadbenita/stacks/study-nuc-power/nuc-command.sh"
```

5. Run `sudo ~/stacks/study-nuc-power/install.sh` on the NUC. It enables magic packets on the existing Ethernet profile and installs a root-owned guard with two specific sudo commands. Check for `Wake-on: g`. The installer does not arm automatic shutdown.
6. Verify LAN wake from S5 in BIOS. With no active print, no pending archive and physical access for recovery, shut down cleanly and trigger `shell_command.study_nuc_power` with operation `wake` from HA. Alternatively run `SSH_ORIGINAL_COMMAND=wake python3 -I /opt/stacks/study-nuc-power/relay.py` on the Beelink. Confirm SSH, camera, Docker, monitoring and observer recovery. A sent packet alone does not establish firmware wake support.
7. After a successful test, run `sudo touch /etc/study-nuc-power-enabled` on the NUC, then enable the HA automatic power helper. The guard remains disabled across updates unless the marker exists.

## Tests and rollback

Run `python3 -m unittest -v` here. The relay accepts read-only commands `camera`, `observer`, `inference` and `check`. The first three return zero on success. The last returns nonzero when the NUC is busy. Never use the shutdown commands for a smoke test.

Disable the automatic helper and remove `/etc/study-nuc-power-enabled` to disarm. To uninstall, restore monitor 57 to `http://192.168.1.77:1984/health.mp4` first. Stop the Beelink availability project, remove only the two restricted key entries and the study-nuc-power sudoers file, then remove the guard. Restore the Ethernet profile to its previous wake setting if desired.

## Adding another camera

Power follows the host and printer. Add each new camera to go2rtc with a stable USB device path and a distinct health URL. Kuma and the wake relay probe the Nebula and both C920s in parallel (`/health.mp4`, `/c920.mp4`, `/c920b.mp4`). All three must return a frame. A confirmed shutdown masks only simultaneous unreachability of all three feeds. Update CAMERAS in health.py and the path list in relay.py together when changing cameras. For a second independent recorder, extend the local archive guard before enabling shutdown. A second printer also needs its own busy-state checks.
