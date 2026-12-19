"""Exercise the exact inline Lambda with no AWS access."""
import os
import sys
import textwrap
import unittest
from datetime import datetime
from pathlib import Path
from unittest.mock import Mock, patch


class StatusTest(unittest.TestCase):
    def setUp(self):
        template = Path(__file__).with_name("stack.yaml").read_text()
        code = template.split("ZipFile: |", 1)[1].split("\n  Api:", 1)[0]
        self.ns = {}
        sdk = Mock()
        self.ssm, self.cw = Mock(), Mock()
        sdk.client.side_effect = {"ssm": self.ssm, "cloudwatch": self.cw}.__getitem__
        with patch.dict(sys.modules, boto3=sdk):
            exec(textwrap.dedent(code), self.ns)
        env = patch.dict(os.environ, LAST="last", ALARM="alarm", DOMAIN="example.org")
        env.start()
        self.addCleanup(env.stop)

    def test_wrong_domain(self):
        self.assertEqual(self.ns["handler"]({}, None)["statusCode"], 403)
        self.ssm.get_parameter.assert_not_called()

    def test_boundaries(self):
        for month, offset in [(1, 2), (7, 3)]:
            for before, after in [("OK", "ALARM"), ("ALARM", "OK")]:
                self.ssm.get_parameter.return_value = {"Parameter": {"Value": before}}
                self.cw.describe_alarms.return_value = {"MetricAlarms": [{"StateValue": after}]}
                for hour, minute, active in [(8, 59, False), (9, 0, True),
                                             (22, 59, True), (23, 0, False)]:
                    self.ssm.reset_mock()
                    self.cw.reset_mock()
                    now = datetime.fromisoformat(
                        f"2026-{month:02}-15T{hour-offset:02}:{minute:02}:00+00:00")
                    self.assertEqual(self.ns["reported"](now), after if active else before)
                    self.assertEqual(self.ssm.put_parameter.called, active)
                    self.assertEqual(self.cw.describe_alarms.called, active)
