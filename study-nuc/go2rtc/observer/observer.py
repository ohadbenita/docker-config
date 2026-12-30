"""Read Moonraker and go2rtc. Keep all inference and recording on the NUC."""
from http.client import HTTPException
import io
import json
import os
import shutil
import tempfile
import time
import urllib.request
from collections import deque
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timezone
from fractions import Fraction
from pathlib import Path

import layers
import av
import numpy as np
import openvino as ov
from PIL import Image, ImageOps

DATA = Path("/data")
PUBLIC = DATA / "public"
ACTIVE = DATA / "active.json"
PRINTER = os.environ.get("MOONRAKER", "http://creality.home.arpa:7125")
FRAME = "http://go2rtc:1984/api/frame.mp4?src=nebula"
RATE = 24
RECENT = deque(maxlen=60)
VIDEO_LIMIT = 48_000_000
VIDEOS = ThreadPoolExecutor(max_workers=1, thread_name_prefix="telegram")
ALERT_BYTES = 6_000_000
LIMIT = int(os.getenv("RECORDING_LIMIT_BYTES", "25000000000"))
HEADROOM = 16 * 1024**2  # MP4 headers, filesystem rounding, status and score writes


def storage_used():
    total = 0
    for path in DATA.rglob("*"):
        stat = path.lstat()
        total += max(stat.st_size, stat.st_blocks * 512)
    return total


def can_capture(used, frames, incoming):
    # The old preview remains until replacement. The new preview and the
    # final movie must both fit alongside all the individual source frames.
    sizes = [frame.stat().st_size for frame in frames] + [incoming]
    needed = incoming + sum(sizes) + sum(sizes[-240:]) + ALERT_BYTES + HEADROOM + VIDEO_LIMIT
    return (used + needed <= LIMIT
            and shutil.disk_usage(DATA).free >= needed + 10 * 1024**3)



def atomic(path, data):
    tmp = path.with_suffix(".tmp")
    tmp.write_bytes(data)
    tmp.replace(path)


def save(path, obj):
    atomic(path, json.dumps(obj, indent=2).encode())


def get(url):
    with urllib.request.urlopen(url, timeout=8) as response:
        return response.read()


def score(model, image):
    # MobileViT model config and test split both use class 1 for failure.
    crop = ImageOps.fit(image.convert("RGB"), (256, 256), method=Image.Resampling.BILINEAR)
    bgr = np.asarray(crop, dtype=np.float32)[:, :, ::-1]
    tensor = np.ascontiguousarray(bgr.transpose(2, 0, 1)[None] / 255)
    normal, failure = model([tensor])[0][0]
    return round(float(1 / (1 + np.exp(normal - failure))), 4)


def render(frames, destination, rate=RATE):
    """Remux independent camera keyframes at a constant playback rate."""
    temp = DATA / (destination.stem + ".tmp.mp4")
    size = sum(len(p) if isinstance(p, bytes) else p.stat().st_size for p in frames)
    # Capture already reserved space for this output. Let file allocation,
    # metadata and the review video consume their share of that allowance.
    reserve = 1024**2
    if storage_used() + size + reserve > LIMIT:
        raise OSError("Recording budget exceeded. Archive completed clips before retrying.")
    with av.open(str(temp), "w", options={"movflags": "+faststart"}) as video:
        for index, path in enumerate(frames):
            source_file = io.BytesIO(path) if isinstance(path, bytes) else str(path)
            with av.open(source_file) as source:
                if index == 0:
                    stream = video.add_stream_from_template(source.streams.video[0])
                packet = next(source.demux(video=0))
                if not packet.is_keyframe or not packet.size:
                    raise ValueError(f"Missing keyframe in {path.name}")
                packet.stream = stream
                packet.pts = packet.dts = index
                packet.duration = 1
                packet.time_base = Fraction(1, rate)
                video.mux(packet)
    with av.open(str(temp)) as result:
        if result.streams.video[0].frames != len(frames):
            raise ValueError("Incomplete timelapse")
    temp.replace(destination)


def update_alert(job, data, now):
    """Keep a bounded in-memory window, even if archiving is paused."""
    if now - job.get("sample", 0) >= 25:
        RECENT.clear()
    RECENT.append(data)
    while RECENT and sum(map(len, RECENT)) > ALERT_BYTES:
        RECENT.popleft()
    path = PUBLIC / ("review-" + job["id"] + ".mp4")
    if job["streak"] < 3:
        return False
    if job["streak"] == 3 or now - job.get("alert_time", 0) >= 60 or not path.exists():
        try:
            if not RECENT:
                return False
            render(RECENT, path, rate=8)
            job["alert_time"] = now
        except Exception as exc:
            print("Review clip unavailable", repr(exc))
            return False
    return path.exists()


def encode_video(source, target):
    """Keep the full duration. Bound both the bitrate and the actual upload size."""
    with av.open(str(source)) as movie:
        frames = movie.streams.video[0].frames
        if not frames:
            raise ValueError("Missing frame count")
        with av.open(str(target), "w", options={"movflags": "+faststart"}) as output:
            stream = output.add_stream("libx264", rate=RATE)
            stream.width, stream.height = 1280, 720
            stream.pix_fmt = "yuv420p"
            stream.thread_count = 2
            stream.options = {"preset": "veryfast", "crf": "23",
                              "maxrate": str(min(16_000_000, 42_000_000 * 8 * RATE // frames)),
                              "bufsize": "3000000"}
            for index, frame in enumerate(movie.decode(video=0)):
                scaled = frame.reformat(width=1280, height=720, format="yuv420p")
                scaled.pts, scaled.time_base = index, Fraction(1, RATE)
                output.mux(stream.encode(scaled))
                if index % 120 == 0 and target.exists() and target.stat().st_size > VIDEO_LIMIT:
                    raise ValueError("Telegram size limit exceeded")
            output.mux(stream.encode())
    with av.open(str(target)) as result:
        if result.streams.video[0].frames != frames or target.stat().st_size > VIDEO_LIMIT:
            raise ValueError("Incomplete or oversized Telegram video")


def publish_video(job, completed):
    clip = job["id"]
    temp = DATA / "telegram.tmp"
    try:
        with tempfile.TemporaryDirectory() as folder:
            target = Path(folder) / "video.mp4"
            encode_video(PUBLIC / (clip + ".mp4"), target)
            if (storage_used() + VIDEO_LIMIT + HEADROOM > LIMIT
                    or shutil.disk_usage(DATA).free < VIDEO_LIMIT + 10 * 1024**3):
                raise OSError("No space for Telegram copy")
            shutil.copyfile(target, temp)
            video = PUBLIC / ("telegram-" + clip + ".mp4")
            temp.replace(video)
            save(PUBLIC / "telegram.json", dict(clip=clip, filename=job["filename"],
                 completed=completed, partial=clip.endswith("-partial") or job.get("had_gap", False)))
            for previous in PUBLIC.glob("telegram-*.mp4"):
                if previous != video:
                    previous.unlink(missing_ok=True)
            print("Telegram video ready", clip, video.stat().st_size)
    except Exception as exc:
        print("Telegram video unavailable", clip, repr(exc))
    finally:
        temp.unlink(missing_ok=True)


def finish(job, completed=None):
    folder = DATA / job["id"]
    frames = archive_frames(folder, job)
    if job.get("mode") == "layers" and len(frames) < job["total_layers"]:
        job["had_gap"] = True
    if frames:
        render(frames, PUBLIC / (job["id"] + ".mp4"))
        print("Finalized", job["id"], len(frames))
    if frames and completed is not None:
        # Block shutdown before releasing active.json, including during encoding.
        save(DATA / "delivery.json", dict(clip=job["id"], completed=completed))
    RECENT.clear()
    (PUBLIC / ("review-" + job["id"] + ".mp4")).unlink(missing_ok=True)
    ACTIVE.unlink()
    (PUBLIC / "preview.mp4").unlink(missing_ok=True)
    # Only discard scratch frames after successfully publishing the complete MP4.
    for frame in frames:
        frame.unlink()
    if job.get("mode") == "layers":
        for sample in folder.glob("[0-9]*.mp4"):
            sample.unlink()
    if frames and completed is not None:
        VIDEOS.submit(publish_video, job, completed)


def completion_time(job):
    notice = DATA / "completion.json"
    if job and notice.exists():
        info = json.loads(notice.read_text())
        stamp = info["completed"]
        if (info["clip"] == job["id"] and -5 <= stamp - job["sample"] <= 120
                and -5 <= time.time() - stamp <= 240):
            return stamp
    return None


def archive_frames(folder, job):
    source = folder / "layers" if job.get("mode") == "layers" else folder
    return sorted(source.glob("*.mp4"))


def align(job, objects):
    if job.get("mode") == "timed":
        return 0
    try:
        offset = objects["virtual_sdcard"]["file_position"]
        z = objects["motion_report"]["live_position"][2]
        layout = layers.plan(PRINTER, job["filename"], job["id"])
        layer = layers.current(layout, offset, z)
    except (OSError, HTTPException, ValueError, KeyError, TypeError, IndexError) as exc:
        if "mode" not in job:
            print("Using timed capture", repr(exc))
            job["mode"] = "timed"
        return 0
    job.update(mode="layers", total_layers=len(layout[0]))
    return layer


def tick(model):
    job = json.loads(ACTIVE.read_text()) if ACTIVE.exists() else None
    try:
        objects = json.loads(get(PRINTER + "/printer/objects/query?print_stats"
                                 "&virtual_sdcard=file_position&motion_report=live_position"))["result"]["status"]
        status = objects["print_stats"]
    except (OSError, HTTPException, ValueError, KeyError, TypeError):
        completed = completion_time(job)
        if completed is not None:
            finish(job, completed)
        raise  # Keep the observer unavailable while Moonraker is offline.
    state, filename = status["state"], status["filename"]
    elapsed = status["print_duration"]
    if state in {"printing", "paused"}:
        # A prior delivery can no longer justify an offline shutdown.
        delivery = DATA / "delivery.json"
        sent = DATA / "sent.json"
        if delivery.exists() and sent.exists() and json.loads(delivery.read_text()) == json.loads(sent.read_text()):
            delivery.unlink()
    if job and state in {"printing", "paused"}:
        (DATA / "completion.json").unlink(missing_ok=True)
    if job and (state in {"complete", "cancelled", "error", "standby"}
                or (state in {"printing", "paused"} and
                    (filename != job["filename"] or elapsed + 2 < job["elapsed"]))):
        done = state == "complete" and filename == job["filename"]
        completed = completion_time(job) if state in {"standby", "complete"} else None
        finish(job, time.time() if done else completed)
        job = None

    report = {"updated": datetime.now(timezone.utc).isoformat(), "state": state,
              "failure_score": None, "review": False}
    report.update(recording_paused=False, limit_bytes=LIMIT)
    interval = 10
    if state == "printing":
        if not job:
            stamp = datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%SZ")
            job = {"id": stamp + ("-partial" if elapsed > 30 else ""),
                   "filename": filename, "streak": 0, "elapsed": elapsed}
        elif "mode" not in job:
            job["mode"] = "timed"  # Preserve pre-upgrade scratch frames.
        folder = DATA / job["id"]
        layer = align(job, objects)
        layered = job["mode"] == "layers"
        if layered:
            interval = 1
        observe = not layered or time.time() - job.get("sample", 0) >= 9.5
        capture = not layered or layer > job.get("layer", 0)
        if not observe and (not capture or job.get("recording_paused")):
            return 1
        data = get(FRAME)
        now = time.time()
        frames = archive_frames(folder, job)
        used = storage_used()
        # Reserve the additional shadow sample when both writes coincide.
        extra = len(data) if layered and observe and capture else 0
        recording = can_capture(used + extra, frames, len(data))
        if recording:
            folder.mkdir(exist_ok=True)
            if layered and observe:
                # The shadow detector still needs fresh timestamped samples.
                sample = folder / f"{time.time_ns()}.mp4"
                atomic(sample, data)
                for old in folder.glob("[0-9]*.mp4"):
                    if old != sample:
                        old.unlink()
            if capture:
                if layered:
                    path = folder / "layers" / f"{layer:08d}.mp4"
                    path.parent.mkdir(exist_ok=True)
                    if layer > job.get("layer", 0) + 1:
                        job["had_gap"] = True
                    job["layer"] = layer
                else:
                    path = folder / f"{time.time_ns()}.mp4"
                atomic(path, data)
                if path not in frames:
                    frames.append(path)
                if len(frames) == 1 or now - job.get("preview", 0) >= 60:
                    render(frames[-240:], PUBLIC / "preview.mp4")
                    job["preview"] = now
        elif not job.get("recording_paused"):
            print("Recording paused for storage. Archive finished clips to resume.")
        if not recording:
            job["had_gap"] = True
        job["recording_paused"] = report["recording_paused"] = not recording
        if not observe:
            save(ACTIVE, job)
            return 1
        with av.open(io.BytesIO(data)) as source:
            image = next(source.decode(video=0)).to_image()
        report.update(capture_mode=job["mode"], layer=job.get("layer"), total_layers=job.get("total_layers"))
        value = score(model, image)
        previous = job["streak"] if now - job.get("sample", 0) < 25 else 0
        job["streak"] = previous + 1 if value >= 0.9 else 0
        report["review_clip"] = update_alert(job, data, now)
        job.update(elapsed=elapsed, sample=now)
        save(ACTIVE, job)
        report.update(failure_score=value, review=job["streak"] >= 3,
                      frames=len(frames), clip=job["id"])
        report["storage_bytes"] = storage_used()
        if recording:
            with (folder / "scores.jsonl").open("a") as history:
                print(json.dumps(report), file=history)
        if report["review"] or len(frames) % 30 == 1:
            print(report)
    else:
        report["storage_bytes"] = storage_used()
    save(PUBLIC / "status.json", report)
    return interval


if __name__ == "__main__":
    PUBLIC.mkdir(exist_ok=True)
    model = ov.Core().compile_model("/app/model.onnx", "CPU", {"INFERENCE_NUM_THREADS": 2})
    print("Ready", ov.__version__, model.get_property("EXECUTION_DEVICES"))
    while True:
        start = time.monotonic()
        try:
            interval = tick(model)
        except Exception as exc:
            interval = 10
            print("Observer error", repr(exc))
            (PUBLIC / "status.json").unlink(missing_ok=True)
        time.sleep(max(0.1, interval - (time.monotonic() - start)))
