import json
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

import av
import layers
import observer as app


class LayerTest(unittest.TestCase):
    def test_plan(self):
        code = b"start\n;LAYER_CHANGE\n;:0.2\nG1\n;LAYER_CHANGE\r\n;Z:0.4\r\n"
        plan = layers.parse(code)
        self.assertEqual(layers.current(plan, 0, 0.2), 0)
        self.assertEqual(layers.current(plan, 6, 0.2), 1)
        self.assertEqual(layers.current(plan, 6, 0.4), 0)
        self.assertEqual(layers.current(plan, len(code), 0.4), 2)
        for bad in (b"", code + code, code + b";LAYER_CHANGE\n"):
            with self.assertRaises(ValueError):
                layers.parse(bad)

    def test_layer_movie(self):
        frame = app.get(app.FRAME)
        stats = dict(state="printing", filename="example.gcode", print_duration=8)
        objects = dict(print_stats=stats, virtual_sdcard={}, motion_report={})

        def get(url):
            if url == app.FRAME:
                return frame
            return json.dumps({"result": {"status": objects}})

        def tick(position, z):
            objects["virtual_sdcard"]["file_position"] = position
            objects["motion_report"]["live_position"] = [0, 0, z]
            return app.tick(None)

        with tempfile.TemporaryDirectory(dir=app.DATA) as d:
            root = Path(d)
            public = root / "public"
            public.mkdir()
            with patch.multiple(app, DATA=root, PUBLIC=public, ACTIVE=root / "active.json", get=get), \
                    patch.object(layers, "plan", return_value=([10, 20, 30], [.2, .4, .6])), \
                    patch.object(app, "score", return_value=.1) as score, \
                    patch.object(app.VIDEOS, "submit", side_effect=lambda fn, *args: fn(*args)):
                self.assertEqual(tick(0, .2), 1)
                tick(10, .2)
                tick(15, .2)
                tick(19, .4)  # hop
                stats["state"] = "paused"
                tick(20, .4)
                stats["state"] = "printing"
                tick(20, .2)  # read-ahead
                tick(22, .4)
                tick(25, .4)
                tick(30, .6)
                self.assertEqual(score.call_count, 1)
                job = json.loads(app.ACTIVE.read_text())
                folder = root / job["id"]
                self.assertEqual(len(app.archive_frames(folder, job)), 3)
                self.assertEqual(len(list(folder.glob("[0-9]*.mp4"))), 1)
                job["sample"] -= 11
                app.save(app.ACTIVE, job)
                tick(35, .6)
                self.assertEqual(score.call_count, 2)
                stats["state"] = "complete"
                tick(40, 10)
                for prefix in ("", "telegram-"):
                    with av.open(str(public / (prefix + job["id"] + ".mp4"))) as movie:
                        self.assertEqual(sum(1 for _ in movie.decode(video=0)), 3)
                self.assertFalse(json.loads((public / "telegram.json").read_text())["partial"])
