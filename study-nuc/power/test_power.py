import io
import json
import tempfile
import unittest
from datetime import datetime, timezone
from pathlib import Path
from unittest.mock import patch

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

    @patch("health.urllib.request.urlopen", side_effect=TimeoutError())
    def test_monitor(self, get):
        with patch.object(health, "OFF", self.data / "expected-off"):
            self.assertEqual(health.health()[0], 503)
            health.OFF.touch()
            self.assertEqual(health.health(), (200, "expected offline"))
            get.side_effect = None
            def good():
                frame = io.BytesIO(b"a" * 1024)
                frame.status = 200
                return frame
            get.side_effect = [good(), TimeoutError()]
            self.assertEqual(health.health()[0], 503)
            get.side_effect = [good(), good()]
            with patch("health.time.time", return_value=9999999999):
                self.assertEqual(health.health(), (200, "camera online"))
            self.assertFalse(health.OFF.exists())
