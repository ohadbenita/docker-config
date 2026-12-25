# Study NUC · Creality Nebula

[Watch the printer](http://192.168.1.77:1984/) from the trusted LAN. The viewer opens a live WebRTC session. The NUC keeps the camera warm even when nobody is watching. It saves no recordings.

The camera supplies H.264 Main at 1920×1080, 30 fps. go2rtc reads one V4L2 source and forwards it to all viewers without transcoding. The nginx viewer exposes the player assets, a fixed WebSocket source and a fresh keyframe check. The WebRTC media flows directly to go2rtc on UDP or TCP 8555. The management API and RTSP are unpublished.

Anyone on 192.168.1.0/24 can watch without a password. Keep the viewer and media ports off the public Internet. The HTTP viewer and health response are unencrypted. The health response contains a camera image.

## Operate

SSH to `ohadbenita@192.168.1.77` and run these from `~/stacks/go2rtc`.

```sh
docker compose ps
docker compose logs --tail 50 -f
docker compose stats --no-stream
```

| Task | Command |
|---|---|
| Stop capture until explicitly started | `docker compose stop` |
| Start and verify both services | `docker compose up -d --wait --wait-timeout 90` |
| Reopen the USB camera after reconnecting it | `docker compose up -d --force-recreate --wait --wait-timeout 90` |
| Inspect recent health failures | `docker inspect --format '{{json .State.Health}}' "$(docker compose ps -q go2rtc)"` |
| Remove this stack and its network | `docker compose down` |

Docker starts at boot. Both services use unless-stopped and rotate local logs. Every 30 seconds go2rtc checks for at least 1 KiB from a fresh MP4 keyframe and the viewer checks the proxied response. Three consecutive failures mark the service unhealthy. Docker restarts exited services. A health failure alone does not trigger a restart.

For Uptime Kuma on Beelink use an HTTP GET monitor for `http://192.168.1.77:1984/health.mp4` with status 200, a 10 s timeout, 60 s interval and two retries. Use GET because the check needs the media response. This stack does not configure notifications. Run this check from another LAN machine.

```sh
curl -fsS --max-time 10 -o /dev/null -w '%{http_code} %{size_download}\n' http://192.168.1.77:1984/health.mp4
```

If the check fails, inspect both services and `ls -l /dev/v4l/by-id/`. Close other programs using the camera. Reconnect USB and recreate the stack if the device number changed or the NUC started without the camera. If the check passes but playback fails, check TCP/UDP 8555 and the advertised address. A keyframe check cannot detect a frozen scene or a broken browser connection.

## Deploy and roll back

The target runs Debian 13 with docker.io, docker-compose v2, Docker enabled and an SSH account in the docker group. This membership grants root-equivalent access. Only the capture device is passed through. UID 1000 and video GID 44 match this host. Verify the USB by-id link before reusing this config. The camera reports a generic serial, so use distinct physical USB paths if adding identical cameras.

Keep 192.168.1.77 stable. If it changes, update compose.yaml, config/go2rtc.yaml, deploy.sh, latency.cjs and monitoring links together. For the logged-in GNOME account, AC idle suspend was disabled with the first command below. The second restores the previous behavior after 900 seconds.

```sh
gsettings set org.gnome.settings-daemon.plugins.power sleep-inactive-ac-type nothing
# Restore only when retiring the camera server
gsettings set org.gnome.settings-daemon.plugins.power sleep-inactive-ac-type suspend
```

From this folder on the admin Mac, run `./deploy.sh`. It copies only the runtime files, validates Compose, pulls pinned images and recreates both services. Expect a brief viewing interruption. Check the player and health URL. To upgrade, update the image tag and digest together in Git. To roll back, run the same script from a checkout of the previous working revision. Merging alone does not deploy.

## Measure latency

On a Mac with Chrome, Node 22+ and SSH key access to the NUC, run the following from this directory.

```sh
deps=$(mktemp -d)
npm install --prefix "$deps" playwright-core@1.66.1
NODE_PATH="$deps/node_modules" node latency.cjs 2 30
```

Arguments select simultaneous tabs and seconds per tab. The test aligns the two clocks using the shortest of 30 SSH round trips. It compares [go2rtc's V4L2 timestamps](https://github.com/AlexxIT/go2rtc/blob/v1.11.0/pkg/v4l2/producer.go) with Chrome's expected display time for sampled frames. It mirrors [Now90000](https://github.com/AlexxIT/go2rtc/blob/v1.11.0/pkg/core/helpers.go) including Go integer wrapping. Recheck that mapping after upgrades. The estimate excludes camera exposure, onboard encoding, USB transit before timestamping and physical display lag. Frame callbacks may sample fewer frames than the decoder processes.

| LAN trial | First frame | Median | p95 | Decoded |
|---|---:|---:|---:|---:|
| One viewer, 20 s | 0.66 s | 52 ms | 87 ms | 605 |
| Two viewers, 30 s, tab A | 2.14 s | 64 ms | 91 ms | 902 |
| Two viewers, 30 s, tab B | 2.16 s | 63 ms | 93 ms | 902 |
| After service restart, 15 s | 1.08 s | 55 ms | 76 ms | 450 |

Headless Chrome reported zero dropped frames, packet loss and freezes in these short trials. Clock sync round trips were about 4–5 ms. Stopping go2rtc returned HTTP 502 through the viewer and starting it restored HTTP 200 with a fresh frame. Reboot and physical USB unplug recovery remain untested.
