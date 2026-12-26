import io
import json
import tempfile
import unittest
from datetime import datetime, timezone
from pathlib import Path
from unittest.mock import patch
from subprocess import CompletedProcess

import guard
import health
import relay


class PowerTests(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.data = Path(temp.name)
        (self.data / "public").mkdir()
        self.report = self.data / "public/status.json"
        self.write("complete")

    def write(self, state):
        self.report.write_text(json.dumps(dict(state=state, updated=datetime.now(timezone.utc).isoformat())))

    def printer(self, state):
        return io.BytesIO(json.dumps({"result": {"status": {"print_stats": {"state": state}}}}).encode())

    @patch("guard.urllib.request.urlopen")
    def test_local_veto(self, get):
        for state in ("printing", "paused", "error", "unknown"):
            get.return_value = self.printer(state)
            self.assertFalse(guard.ready(self.data, True))
        for state in ("complete", "cancelled", "standby"):
            get.return_value = self.printer(state)
            self.assertTrue(guard.ready(self.data))
        self.write("printing")
        get.return_value = self.printer("complete")
        self.assertFalse(guard.ready(self.data))
        self.write("complete")
        with patch("guard.time.time", return_value=9999999999):
            get.return_value = self.printer("complete")
            self.assertFalse(guard.ready(self.data))
        get.side_effect = TimeoutError()
        self.assertFalse(guard.ready(self.data))
        self.assertTrue(guard.ready(self.data, True))
        for name in ("active.json", "job.tmp.mp4"):
            (self.data / name).touch()
            self.assertFalse(guard.ready(self.data, True))
            (self.data / name).unlink()

    @patch("relay.socket.socket")
    def test_packet(self, sock):
        with patch.object(relay, "OFF", self.data / "expected-off"):
            relay.OFF.touch()
            self.assertEqual(relay.run("wake"), 0)
            self.assertFalse(relay.OFF.exists())
            send = sock.return_value.__enter__.return_value.sendto
            self.assertEqual(send.call_count, 3)
            send.assert_called_with(bytes.fromhex("ff" * 6 + "48210b5891f9" * 16), ("192.168.1.255", 9))
            self.assertEqual(relay.run("uname"), 2)

    @staticmethod
    def frame():
        frame = io.BytesIO(b"a" * 1024)
        frame.status = 200
        return frame

    @patch("health.urllib.request.urlopen", side_effect=TimeoutError())
    def test_monitor(self, get):
        with patch.object(health, "OFF", self.data / "expected-off"):
            self.assertEqual(health.health()[0], 503)
            health.OFF.touch()
            self.assertEqual(health.health(), (200, "expected offline"))
            for i, camera in enumerate(health.CAMERAS, 1):
                def partial(url, timeout):
                    if url == camera:
                        raise TimeoutError()
                    return self.frame()
                get.side_effect = partial
                self.assertEqual(health.health(), (503, f"camera {i} unreachable"))
            get.side_effect = lambda url, timeout: self.frame()
            with patch("health.time.time", return_value=9999999999):
                self.assertEqual(health.health(), (200, "camera online"))
            self.assertFalse(health.OFF.exists())

    @patch("relay.urllib.request.urlopen")
    def test_third_camera_required_by_monitor_and_wake(self, get):
        def short(url, timeout):
            frame = self.frame()
            if url.endswith("/c920b.mp4"):
                frame.truncate(128)
            return frame

        get.side_effect = short
        with patch.object(health, "OFF", self.data / "expected-off"):
            self.assertEqual(health.health(), (503, "camera 3 bad frame"))
        self.assertFalse(relay.online("camera"))
        get.reset_mock()
        get.side_effect = lambda url, timeout: self.frame()
        self.assertTrue(relay.online("camera"))
        self.assertCountEqual([c.args[0] for c in get.call_args_list], health.CAMERAS)

    @patch("relay.subprocess.run")
    def test_off_marker_requires_acknowledgement(self, run):
        with patch.object(relay, "OFF", self.data / "expected-off"):
            run.return_value = CompletedProcess([], 255)
            self.assertEqual(relay.run("idle"), 255)
            self.assertFalse(relay.OFF.exists())
            run.return_value = CompletedProcess([], 0)
            self.assertEqual(relay.run("check"), 0)
            self.assertFalse(relay.OFF.exists())
            self.assertEqual(relay.run("idle"), 0)
            self.assertTrue(relay.OFF.exists())

    @patch("guard.subprocess.call")
    @patch("guard.subprocess.check_output", return_value="Wake-on: g")
    @patch("guard.ready", return_value=True)
    def test_defer_shutdown_until_ssh_can_reply(self, ready, wol, call):
        with patch.object(guard, "DATA", self.data), patch.object(Path, "is_file", return_value=True), \
                patch.object(Path, "read_text", return_value="1"):
            call.return_value = 0
            self.assertEqual(guard.main("outlet-off"), 0)
            ready.assert_called_once_with(self.data, True)
            cmd = call.call_args[0][0]
            self.assertEqual(cmd[0], "/usr/bin/systemd-run")
            self.assertIn("--on-active=5s", cmd)
            self.assertEqual(cmd[-3:], ["/usr/bin/systemctl", "poweroff", "--no-block"])
            call.return_value = 1
            self.assertEqual(guard.main("idle"), 1)
            wol.return_value = "Wake-on: d"
            self.assertEqual(guard.main("idle"), 1)
            self.assertEqual(call.call_count, 2)
