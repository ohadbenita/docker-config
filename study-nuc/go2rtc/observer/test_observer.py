"""Exercise the print lifecycle in a temporary directory with a real keyframe."""
import json
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

import av
import observer as app


class TestObserver(unittest.TestCase):
    def setUp(self):
        worker = patch.object(app.VIDEOS, "submit", side_effect=lambda fn, *args: fn(*args))
        self.submit = worker.start()
        self.addCleanup(worker.stop)

    def test_finish_at_budget_with_review(self):
        frame = app.get(app.FRAME)
        status = dict(state="printing", filename="budget", print_duration=10)

        def get(url):
            if url == app.FRAME:
                return frame
            return json.dumps({"result": {"status": {"print_stats": status}}})

        with tempfile.TemporaryDirectory(dir=app.DATA) as d:
            root = Path(d)
            public = root / "public"
            public.mkdir()
            with patch.multiple(app, DATA=root, PUBLIC=public, ACTIVE=root / "active.json",
                                get=get, ALERT_BYTES=3 * len(frame)), \
                    patch.object(app, "score", return_value=0.96) as inference:
                # Exactly one frame, preview, final movie and full review window.
                limit = app.storage_used() + app.HEADROOM + app.ALERT_BYTES + app.VIDEO_LIMIT + 3 * len(frame)
                with patch.object(app, "LIMIT", limit):
                    for _ in range(4):
                        app.tick(None)
                    report = json.loads((public / "status.json").read_text())
                    self.assertEqual(report["frames"], 1)
                    self.assertTrue(report["recording_paused"])
                    self.assertTrue(report["review_clip"])
                    self.assertEqual(inference.call_count, 4)
                    self.assertLess(app.storage_used(), limit)
                    status["state"] = "complete"
                    app.tick(None)
                    self.assertFalse(app.ACTIVE.exists())
                    with av.open(str(public / (report["clip"] + ".mp4"))) as clip:
                        self.assertEqual(sum(1 for _ in clip.decode(video=0)), 1)

    def test_cancel_and_encoder_failure_preserve_archive(self):
        frame = app.get(app.FRAME)
        for state in ("cancelled", "error", "complete"):
            with self.subTest(state=state), tempfile.TemporaryDirectory(dir=app.DATA) as d:
                root = Path(d)
                public = root / "public"
                public.mkdir()
                active = root / "active.json"
                job = dict(id="20261225T181944Z", filename="example", elapsed=20)
                app.save(active, job)
                folder = root / job["id"]
                folder.mkdir()
                (folder / "1.mp4").write_bytes(frame)
                stats = dict(state=state, filename="example", print_duration=30)
                payload = json.dumps({"result": {"status": {"print_stats": stats}}})
                with patch.multiple(app, DATA=root, PUBLIC=public, ACTIVE=active), \
                        patch.object(app, "get", return_value=payload), \
                        patch.object(app, "encode_video", side_effect=ValueError("test")) as encoder:
                    app.tick(None)
                    self.assertEqual(encoder.called, state == "complete")
                    self.assertFalse(active.exists())
                    self.assertTrue((public / (job["id"] + ".mp4")).exists())
                    self.assertFalse((public / "telegram.json").exists())

    def test_ha_completion_after_printer_disconnect(self):
        frame = app.get(app.FRAME)
        with tempfile.TemporaryDirectory(dir=app.DATA) as d:
            root = Path(d)
            public = root / 'public'
            public.mkdir()
            clip = '20261226T090457Z'
            folder = root / clip
            folder.mkdir()
            (folder / '1.mp4').write_bytes(frame)
            stamp = int(app.time.time())
            active = root / 'active.json'
            app.save(active, dict(id=clip, filename='NUC one-piece_PETG_7h48m9s.gcode', sample=stamp - 4))
            with patch.multiple(app, DATA=root, PUBLIC=public, ACTIVE=active), \
                    patch.object(app, 'get', side_effect=TimeoutError):
                for notice in (None, dict(clip=clip, completed=stamp - 300),
                               dict(clip=clip + '-partial', completed=stamp)):
                    if notice:
                        app.save(root / 'completion.json', notice)
                    with self.assertRaises(TimeoutError):
                        app.tick(None)
                    self.assertTrue(active.exists())
                app.save(root / 'completion.json', dict(clip=clip, completed=stamp))
                for _ in range(2):
                    with self.assertRaises(TimeoutError):
                        app.tick(None)
                self.submit.assert_called_once()
                self.assertFalse(active.exists())
                self.assertEqual(json.loads((root / 'delivery.json').read_text()),
                                 dict(clip=clip, completed=stamp))
                self.assertEqual(json.loads((public / 'telegram.json').read_text())['completed'], stamp)
                with av.open(str(public / ('telegram-' + clip + '.mp4'))) as video:
                    self.assertEqual(sum(1 for _ in video.decode(video=0)), 1)

    def test_lifecycle(self):
        frame = app.get(app.FRAME)
        status = dict(state="printing", filename="example", print_duration=120)
        model = app.ov.Core().compile_model("/app/model.onnx", "CPU")

        def get(url):
            if url == app.FRAME:
                return frame
            return json.dumps({"result": {"status": {"print_stats": status}}})

        with tempfile.TemporaryDirectory(dir=app.DATA) as d:
            root = Path(d)
            public = root / "public"
            public.mkdir()
            report = public / "status.json"
            with patch.multiple(app, DATA=root, PUBLIC=public, ACTIVE=root / "active.json", get=get):
                app.tick(model)
                result = json.loads(report.read_text())
                self.assertTrue(0 <= result["failure_score"] <= 1)
                job = result["clip"]
                # Simulate a nearly full archive without writing gigabytes.
                with patch.object(app, "LIMIT", app.storage_used() + app.HEADROOM + len(frame)):
                    app.tick(model)
                    blocked = json.loads(report.read_text())
                    self.assertTrue(blocked["recording_paused"])
                    self.assertEqual(blocked["frames"], 1)
                    self.assertIsNotNone(blocked["failure_score"])
                    self.assertFalse(app.can_capture(app.storage_used(), [], len(frame)))
                status["state"] = "paused"
                app.tick(model)
                self.assertEqual(len(list((root / job).glob("*.mp4"))), 1)
                status["state"] = "printing"
                with patch.object(app, "score", return_value=0.95):
                    for _ in range(3):
                        app.tick(model)
                self.assertTrue(json.loads(report.read_text())["review"])
                self.assertFalse(json.loads(report.read_text())["recording_paused"])
                self.assertTrue(json.loads(report.read_text())["review_clip"])
                alert = public / ("review-" + job + ".mp4")
                with av.open(str(alert)) as video:
                    self.assertEqual(video.streams.video[0].average_rate, 8)
                    self.assertEqual(sum(1 for _ in video.decode(video=0)), 5)
                status["state"] = "complete"
                with patch.object(app, "render", side_effect=OSError("test")):
                    with self.assertRaises(OSError):
                        app.tick(model)
                self.assertTrue(app.ACTIVE.exists())
                app.tick(model)
                self.assertFalse(app.ACTIVE.exists())
                self.submit.assert_called_once()
                ready = json.loads((public / "telegram.json").read_text())
                self.assertEqual(ready["clip"], job)
                self.assertTrue(ready["partial"])
                with av.open(str(public / ("telegram-" + job + ".mp4"))) as video:
                    self.assertEqual(sum(1 for _ in video.decode(video=0)), 4)
                self.assertFalse(alert.exists())
                self.assertFalse(app.RECENT)
                self.assertFalse((public / "preview.mp4").exists())
                with av.open(str(public / (job + ".mp4"))) as clip:
                    self.assertEqual(clip.streams.video[0].average_rate, 24)
                    self.assertEqual(sum(1 for _ in clip.decode(video=0)), 4)


if __name__ == "__main__":
    unittest.main()
