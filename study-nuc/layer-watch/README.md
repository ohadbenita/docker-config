# Study NUC wall-height experiment

This independent Compose project logs evidence of sustained apparent height loss in a narrow set of views. It never sends notifications or commands. It shares only the observer's read-only recording directory. No video is duplicated. Docker local logs rotate at 3 × 2 MB. Logs may disappear on container replacement. There is no inbound port, HA entity or dependency from the camera stack.

## Operate

Copy this directory to ~/stacks/layer-watch alongside ~/stacks/go2rtc. Run the following from layer-watch.

```sh
docker compose up -d --build --wait
docker compose logs -f --tail=20 --no-log-prefix shadow
docker compose exec -T shadow python -B -c 'import unittest; exec(open("/dev/stdin").read()); unittest.main()' < test_watch.py
```

Run `docker compose down` here to remove the experiment. The pulse checks loop liveness only. Inspect the state and frame timestamps for coverage. With the host asleep or recording paused there are no measurements.

## Interpret a sample

- Download the active job from Moonraker once into memory (32 MB maximum). Expect Creality-style LAYER_CHANGE and ;:Z markers, relative extrusion and TYPE:Outer wall comments. Compare file position to byte offsets, require live Z within 0.09 mm. Unaligned samples include Z hops. The sample may precede telemetry by several seconds, particularly near transitions.
- Look for repeated long straight Y walls in G-code. Because the bed translates in Y, the projected line of a fixed-X wall is approximately stationary on this gantry camera. Search vertically for a curved, bright foreground edge at 960 × 540. The curve was fitted to the Arc Side job. Require at least 55 of 105 columns and reject competing edges. This measures one visible contour. It does not map each pixel to a toolpath or verify which wall produced an edge.
- Collect at least two measurements per contributing layer and five prior usable layers in a twelve-layer window. A downward shift of at least 8 pixels on the preceding layer and 10 on the current one relative to the older median logs possible_lag. These thresholds are experimental. A skipped layer number or a change with no shared wall resets the baseline.
- unclear, unaligned, unsupported_geometry, unsupported_plan and collecting are inconclusive. tracking means the threshold was not met. No outcome proves flow. Dark filament, camera movement, obstructions, infill, wall transitions and short or curved paths can defeat the check. Never use this alone to stop a printer.

Before alerting, replay labelled good and failed jobs, measure coverage and false positives per print, and compare detection delay against nozzle footage. Keep independent labels for under-extrusion and spaghetti. A synthetic pixel shift tests the measurement only.
