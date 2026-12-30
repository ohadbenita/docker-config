# Study NUC · Creality Nebula and Logitech C920

[Open the print monitor](http://192.168.1.77:1984/print.html) or [watch the camera alone](http://192.168.1.77:1984/) from the trusted LAN. The viewer opens a live WebRTC session. The NUC keeps the camera warm even when nobody is watching. Only the observer saves images, while Moonraker reports printing.

The Nebula supplies H.264 Main at 1920×1080, 30 fps. go2rtc reads one V4L2 source and forwards it to all viewers without transcoding. The nginx viewer exposes the player assets, three allowlisted WebSocket sources and a fresh keyframe check. The WebRTC media flows directly to go2rtc on UDP or TCP 8555. The management API is unpublished. The proxy permits only the Home Assistant host at 172.16.0.9 to open RTSP on TCP 8554 for the Nebula and 8557 for the first C920 and 8559 for the second C920. That host can also read the status JSON.

[Third view](http://192.168.1.77:1984/stream.html?src=c920b&mode=webrtc) uses the C920 with serial F697F9AF. FFmpeg converts MJPEG to 1080p15 H.264 without audio. The native H.264 feed did not supply reliable keyframes to new viewers. WebRTC uses TCP/UDP 8558. Check /c920b.mp4 for a fresh frame. Home Assistant uses `rtsp://192.168.1.77:8559/c920b` over TCP.

[Opposite view](http://192.168.1.77:1984/stream.html?src=c920&mode=webrtc) uses a separate go2rtc instance with FFmpeg. The C920 supplies MJPEG, encoded once at 1080p15 in low-latency H.264. No microphone is passed through. UDP and TCP 8556 carry its WebRTC media. The frame probe is /c920.mp4. Telegram, OpenVINO and the archived timelapse still use the Nebula.

Anyone on 192.168.1.0/24 can watch without a password. Keep the viewer and media ports off the public Internet. The HTTP viewer, timelapses and health response are unencrypted. The health response contains a camera image.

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
| Start and verify all services | `docker compose up -d --wait --wait-timeout 90` |
| Reopen the USB camera after reconnecting it | `docker compose up -d --no-deps --force-recreate go2rtc # or c920 or c920b` |
| Inspect recent health failures | `docker inspect --format '{{json .State.Health}}' "$(docker compose ps -q go2rtc)"` |
| Remove this stack and its network | `docker compose down` |

Docker starts at boot. All services use unless-stopped and rotate local logs. Every 30 seconds go2rtc checks for at least 1 KiB from a fresh MP4 keyframe and the viewer checks the proxied response. Three consecutive failures mark the service unhealthy. Docker restarts exited services. A health failure alone does not trigger a restart.

[Beelink Uptime Kuma monitor 57](http://192.168.1.167:3001/dashboard/57) checks [the Beelink availability service](../power/README.md) which fetches `http://192.168.1.77:1984/health.mp4` with status 200, a 10 s timeout, 60 s interval and two retries. Use GET because the check needs the media response. The existing Telegram - Infra Alerts channel is enabled in Kuma. This monitor covers camera availability only. Run this check from another LAN machine.

```sh
curl -fsS --max-time 10 -o /dev/null -w '%{http_code} %{size_download}\n' http://192.168.1.77:1984/health.mp4
```

If the check fails, inspect the viewer and go2rtc and `ls -l /dev/v4l/by-id/`. Close other programs using the camera. Reconnect USB and recreate the stack if the device number changed or the NUC started without the camera. If the check passes but playback fails, check TCP/UDP 8555 and the advertised address. A keyframe check cannot detect a frozen scene or a broken browser connection.

## Deploy and roll back

The target runs Debian 13 with docker.io, docker-compose v2, Docker enabled and an SSH account in the docker group. This membership grants root-equivalent access. Only go2rtc receives the capture device. UID 1000 and video GID 44 match this host. Verify the USB by-id link before reusing this config. The camera reports a generic serial, so use distinct physical USB paths if adding identical cameras.

The camera service uses 192.168.1.77 on wired Ethernet with Wake-on-LAN. Wi-Fi provides backup SSH at a separate DHCP address. See [the power runbook](../power/README.md). If it changes, update compose.yaml, config/go2rtc.yaml, deploy.sh, latency.cjs and monitoring links together.

### Disable AC idle suspend

Configure the GNOME desktop and the Debian GDM login screen separately. After a headless boot the greeter runs as Debian-gdm. Its 900-second idle timer suspended this host even with the desktop preference disabled. Wake packets did not resume that sleep state. Scheduled shutdown and Ethernet wake from power-off are separate.

Run the first command as the desktop user. For the remaining commands, use an administrator account while the greeter is active. They target the GDM profile through its session bus.

```sh
gsettings set org.gnome.settings-daemon.plugins.power sleep-inactive-ac-type nothing
runtime="/run/user/$(id -u Debian-gdm)"
gdm_power() {
    sudo -H -u Debian-gdm env DCONF_PROFILE=gdm XDG_RUNTIME_DIR="$runtime" \
        DBUS_SESSION_BUS_ADDRESS="unix:path=$runtime/bus" \
        gsettings "$1" org.gnome.settings-daemon.plugins.power "$2" "$3"
}
gdm_power set sleep-inactive-ac-type nothing
gdm_power set sleep-inactive-ac-timeout 0
```

Leave the login screen untouched for at least 17 minutes. Check that the count in `/sys/power/suspend_stats/success` stays unchanged and that the clips URL and both camera probes remain reachable. Inspect the previous suspend interval with `systemctl show systemd-suspend.service -p ExecMainStartTimestamp -p ExecMainExitTimestamp`.

To restore the original AC policy, use the same function to run `gdm_power set sleep-inactive-ac-timeout 900` and `gdm_power set sleep-inactive-ac-type suspend`. As the desktop user, run `gsettings set org.gnome.settings-daemon.plugins.power sleep-inactive-ac-type suspend`.

### Deploy the stack

From this folder on the admin Mac, run `./deploy.sh`. It copies the stack files, validates Compose, pulls pinned images, builds the observer and recreates all services. Expect a brief viewing interruption. Check the player and health URL. To upgrade, update the image tag and digest together in Git. To roll back, run the same script from a checkout of the previous working revision. Merging alone does not deploy.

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

## Print observer

The observer only sends GET requests to Moonraker at `creality.home.arpa:7125`. It checks idle printers about every ten seconds. During supported prints it polls about once per second and keeps AI scoring and failure review on their independent ten-second schedule.

### Layer timelapses

The observer reads the sliced file once per job and maps virtual SD byte offsets to increasing Creality Print LAYER_CHANGE markers with ;: or ;Z: heights. It takes the first available Nebula frame when live Z agrees with the layer height within 0.09 mm. Numbered frames in the job's layers directory and the last saved layer in active.json prevent duplicates across pauses and restarts. One rolling timestamped sample feeds the separate layer checker. Preview, archive and Telegram use the numbered frames. No parking, printer commands, slicer changes or waits are required. The nozzle and bed remain in motion.

Check capture_mode, layer, total_layers and frames in status.json. Missing telemetry at startup, inaccessible files, unsupported markers or files over 64 MB select timed capture for the job. A late wake, very fast layer, read-ahead, camera outage or storage pause can skip a layer. Missing layers mark the Telegram copy partial. Roll back only between jobs by rebuilding the previous observer image.

During printing it requests a fresh H.264 keyframe over the private Compose network, stores it locally and runs OpenVINO on the CPU. It needs no Docker socket, USB device or GPU access. Stopping the observer leaves live video running. If the printer is offline the observer can become unhealthy while the camera stays up.

- [Live status](http://192.168.1.77:1984/clips/status.json) includes the last observation in UTC. Treat readings older than 45 seconds as stale. For errors use `docker compose logs --tail 50 observer`.
- [Recent preview](http://192.168.1.77:1984/clips/preview.mp4) refreshes roughly once a minute during printing and holds up to 240 frames. [The archive](http://192.168.1.77:1984/clips/) contains completed MP4s named by UTC start time. A late start adds a partial suffix. The first print includes initial samples captured at a faster cadence during deployment.
- Playback is 24 fps, so 240 captured layers play in 10 seconds. The observer pauses capture during a pause and resumes the active job after restart. Completion, cancellation, error, standby, a different file or a reset print timer closes the clip. Loss of network alone does not finalize it.
- The host directory `~/stacks/go2rtc/data` holds the active job, scratch frames, per-job scores and public files. Keep it out of Git. Finalization remuxes the frames without video transcoding, checks frame count and atomically publishes the MP4 before removing scratch frames. The observer enforces a 25 GB (decimal) application budget via RECORDING_LIMIT_BYTES. It counts all files under data, reserves room for another preview and the final MP4 plus 16 MiB of overhead, and keeps at least 10 GiB free on the filesystem. This is an application check, not an OS quota. At the limit, recording and score history pause while live inference continues. The dashboard displays storage and a pause warning. Move finished clips outside data to resume. Archived clips are never automatically deleted. Check `du -sh data; df -h data` on the NUC. At 121 KB per frame, expect about 28 MB for 230 layers, varying with image complexity.
- To retire the observer while preserving recordings, use `docker compose stop observer`. Reverting to the original camera-only revision also requires removing the orphan observer with `docker compose up -d --remove-orphans` in this project.

### Advisory detection

The image downloads [MobileViT-XXS](https://huggingface.co/Masamsa/3d-print-failure-mobilevit-xxs) at build time, verifies SHA-256 and runs inference locally. The model card reverses the labels in one table. The config, inference example and [test dataset](https://huggingface.co/datasets/Masamsa/3d-print-failure-detection) agree that index 1 represents failure. The observer uses a centered 256-pixel square crop, BGR channels and 0–1 scaling. Keep the printed object near the center. Edges can fall outside the crop.

On the 272 published test images, scores of at least 0.90 flagged 44 of 87 failures and 0 of 185 normal images. At 0.50 the counts were 84 and 14. These are single-image checks on the model author's data. Local accuracy and the three-sample rule need labeled prints from this camera. A score of at least 0.90 for three successive checks shows a review warning on the dashboard and in logs. The AI never pauses a print or powers off the printer. HA manages Telegram notifications and user-confirmed actions separately.

Run the lifecycle test from the deployed directory on the NUC. It uses a live keyframe, isolated temporary storage and simulated printer responses, including a failed render followed by a retry.

```sh
docker compose run --rm --no-deps -T -v "$PWD/observer/test_observer.py:/app/test_observer.py:ro" observer python test_observer.py
```

## Home Assistant

[3D printing](https://hass.benita.click/lovelace/3d-printing) uses the Generic Camera entity `camera.study_room_study_nuc_creality_nebula` with `rtsp://192.168.1.77:8554/nebula` over TCP. The third card uses `camera.study_room_study_nuc_logitech_c920_b` with `rtsp://192.168.1.77:8559/c920b`. The second card uses `camera.study_room_study_nuc_logitech_c920` with `rtsp://192.168.1.77:8557/c920`. nginx.conf restricts RTSP to the Synology host. viewer.conf separately allows it to read /clips/status.json. Keep both allowlists in sync if the host address changes. The [Home Assistant package](https://github.com/ohadbenita/homeassistant/blob/master/packages/3d_printing.yaml) supplies the score as a percentage, review flag, observation timestamp and frame count. The dashboard and archive links require LAN access. The Home Assistant camera uses HA's own authenticated connection.

After adding the observer, two simultaneous Chrome tabs decoded 454 frames each over 15 seconds with median delay around 64 ms and p95 of 81 and 96 ms. Neither reported freezes, drops or lost packets. These figures are for direct WebRTC. HA can use a different playback path.


### Telegram review clip

While printing, the observer keeps the latest 60 sampled keyframes (up to 6 MB) in memory. At three consecutive high scores it publishes a job-specific 8 fps MP4 under `/clips/review-<clip>.mp4` and sets `review_clip` in status JSON. The clip covers up to ten minutes, refreshes every minute while the warning persists and is removed when the job closes. It can still be generated when archive recording is paused. Gaps of 25 seconds or more reset the rolling window. HA can fetch this exact path from the Synology host. It has no access to the full archive through this exception.

The observer has no bot credentials or printer command endpoints. The [HA configuration](https://github.com/ohadbenita/homeassistant/tree/master/packages) owns Telegram delivery, sender checks and printer actions.

The [experimental wall-height watcher](../layer-watch/) runs separately and reads existing frames. It has no control or alert path.

## USB recovery

On the NUC, install the following line once with the stack owner's crontab. Remove the line before uninstalling. This checks for a changed device number on running containers each minute and recreates only the affected producer. It skips unplugged devices and intentionally stopped services. If the number is unchanged and the camera remains unhealthy, use the manual command above. A service missing at cold boot may need manual startup after reconnecting USB.

```cron
* * * * * /bin/sh "$HOME/stacks/go2rtc/recover-usb.sh"
```

### Telegram follow-up after completion

Only a matching Moonraker completion queues an upload copy. A single background worker transcodes the finished Nebula archive at 720p24 with H.264, targeting 42 MB and rejecting files over 48 MB or with missing frames. Temporary encoding uses the container's memory-backed /tmp. Capture reserves 48 MB in the 25 GB budget. The newest Telegram copy replaces the previous upload copy. Full-resolution archives remain untouched.

Home Assistant on 172.16.0.9 checks /clips/telegram.json every ten seconds for up to 30 attempts. It checks the filename, completion time and available clip ID before fetching /clips/telegram-<clip>.mp4 and uploading it to the existing notification group. Partial recordings are labeled. The summary and snapshot run independently. The NUC has no bot credential. If the follow-up is missing, check the observer logs for "Telegram video", the HA automation trace and the 10-minute shutdown window. A failed or late encode does not replay on startup.

Run the lifecycle tests from this directory on the NUC with both cameras reachable and the observer image built.

```sh
docker compose run --rm --no-deps -v "$PWD/observer:/test:ro" -w /test observer python -B -m unittest -v
```
