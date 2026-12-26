import unittest

import numpy as np

from watch import ARC, X, Plan, Trend, edge, gcode_path

BLOCK = b";LAYER_CHANGE\r\n;:0.2\r\n;TYPE:Outer wall\nG1 X10 Y20\nG1 Y80 E3\n"


class TestWatch(unittest.TestCase):
    def test_position_and_live_z(self):
        p = Plan(b";x\n" + BLOCK + BLOCK.replace(b"0.2", b"0.4"))
        self.assertIsNone(p.layer(1, .2))
        self.assertEqual(p.layer(3, .2), 1)
        self.assertEqual(p.layer(3 + len(BLOCK), .4), 2)
        self.assertIsNone(p.layer(3 + len(BLOCK), .2))
        self.assertIsNone(p.layer(len(p.code), .4))
        self.assertEqual(p.walls(1), {(10, 2, 8)})
        self.assertFalse(Plan(BLOCK.replace(b"E3", b"E-3")).walls(1))
        with self.assertRaises(ValueError):
            Plan(BLOCK + BLOCK)

    def test_path(self):
        self.assertTrue(gcode_path("test/a b#.gcode").endswith("test/a%20b%23.gcode"))
        with self.assertRaises(ValueError):
            gcode_path("../bad")

    def test_occlusion_and_shift(self):
        a = np.zeros((540, 960), np.uint8)
        self.assertIsNone(edge(a)[0])
        a[:, X] = (np.arange(540)[:, None] >= ARC + 12) * 170
        self.assertAlmostEqual(edge(a)[0], 12, delta=1)
        a[:, :450] = 0
        self.assertIsNone(edge(a)[0])

    def test_sustained_only(self):
        t = Trend()
        def feed(i, shift):
            t.observe(i, {1}, shift)
            return t.observe(i, {1}, shift)["state"]
        for i in range(1, 8):
            self.assertNotEqual(feed(i, 0), "possible_lag")
        self.assertEqual(feed(8, 14), "tracking")
        self.assertEqual(feed(9, 12), "possible_lag")
        self.assertEqual(feed(10, 0), "tracking")
        self.assertEqual(feed(12, 15), "collecting")
        self.assertEqual(t.observe(13, set(), 15)["state"], "unsupported_geometry")

    def test_unsupported_plan_cached(self):
        from unittest.mock import patch
        from tempfile import TemporaryDirectory
        from pathlib import Path
        from watch import Watch
        with TemporaryDirectory() as folder, patch("watch.DATA", Path(folder)), patch("watch.fetch", return_value=b"") as fetch:
            (Path(folder) / "active.json").write_text('{"id":"20261225T181944Z","filename":"part.gcode"}')
            w = Watch()
            for _ in range(2):
                self.assertEqual(w.poll()["state"], "unsupported_plan")
            fetch.assert_called_once()

    def test_fixed_view(self):
        from watch import thickness, second_view
        from unittest.mock import patch
        a = np.zeros((540, 960), np.uint8)
        self.assertIsNone(thickness(a))
        y = np.arange(540)[:, None] + np.rint(.25 * (np.arange(960) - 255))
        a[(y >= 320) & (y < 370)] = 180
        self.assertEqual(thickness(a), 50)
        with patch("watch.urlopen", side_effect=TimeoutError()):
            self.assertTrue(second_view()["c920_error"])

    def test_late_boot_partial_archive(self):
        from unittest.mock import patch
        from tempfile import TemporaryDirectory
        from pathlib import Path
        from watch import Watch
        with TemporaryDirectory() as folder, patch("watch.DATA", Path(folder)), patch("watch.fetch", return_value=BLOCK):
            meta = Path(folder) / "active.json"
            meta.write_text('{"id":"20261225T181944Z-partial","filename":"print.gcode"}')
            w = Watch()
            self.assertEqual(w.poll()["state"], "waiting")
            meta.write_text('{"id":"20261225T181944Z-partial/..","filename":"print.gcode"}')
            with self.assertRaises(ValueError):
                w.poll()
