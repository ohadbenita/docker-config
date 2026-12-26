import base64
import json
import tempfile
import time
import unittest
from pathlib import Path
from unittest.mock import patch

import completion
import guard
import relay


class CompletionTests(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.root = Path(folder.name)
        (self.root / 'public').mkdir()
        self.clip = '20261226T090457Z'
        self.now = int(time.time())
        self.name = 'NUC one-piece_PETG_7h48m9s.gcode'
        self.encoded = base64.b64encode(self.name.encode()).decode()
        self.action = f'complete:{self.now}:{self.clip}:{self.encoded}'
        self.job = dict(id=self.clip, filename=self.name, sample=self.now - 4)
        completion.save(self.root / 'active.json', self.job)

    def test_matching_notice(self):
        for invalid in (self.action + ';wake', self.action.replace(self.clip, self.clip + '-partial'),
                        self.action.replace(self.encoded, 'dGVzdA=='),
                        self.action.replace(str(self.now), str(self.now - 300))):
            self.assertFalse(completion.receive(self.root, invalid))
        self.assertFalse((self.root / 'completion.json').exists())
        for expected in (self.clip, 'auto'):
            self.assertTrue(completion.receive(self.root, self.action.replace(self.clip, expected)))
            self.assertEqual(json.loads((self.root / 'completion.json').read_text()),
                             dict(clip=self.clip, completed=self.now))
        self.job['sample'] -= 180
        completion.save(self.root / 'active.json', self.job)
        self.assertFalse(completion.receive(self.root, self.action))

    @patch('relay.subprocess.run')
    def test_notices_do_not_mark_outages(self, run):
        run.return_value.returncode = 0
        with patch.object(relay, 'OFF', self.root / 'expected-off'):
            for command in (self.action, 'sent:' + self.clip):
                self.assertEqual(relay.run(command + ' idle'), 2)
                self.assertEqual(relay.run(command), 0)
                self.assertEqual(run.call_args.args[0][-1], command)
                self.assertFalse(relay.OFF.exists())
        self.assertEqual(run.call_count, 2)

    @patch('guard.urllib.request.urlopen', side_effect=TimeoutError)
    def test_offline_requires_delivered_job(self, _):
        (self.root / 'active.json').unlink()
        delivery = dict(clip=self.clip, completed=self.now)
        completion.save(self.root / 'delivery.json', delivery)
        completion.save(self.root / 'public/telegram.json', delivery)
        self.assertFalse(guard.ready(self.root, True))
        self.assertFalse(completion.receive(self.root, 'sent:' + self.clip + '-partial'))
        self.assertTrue(completion.receive(self.root, 'sent:' + self.clip))
        self.assertTrue(guard.ready(self.root))
        with patch('guard.time.time', return_value=self.now + 1801):
            self.assertFalse(guard.ready(self.root))
        (self.root / 'active.json').touch()
        self.assertFalse(guard.ready(self.root))
