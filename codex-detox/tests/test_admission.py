"""Regression gates shared by the review, workflow and schedule writers."""
import sys
import unittest
from test_workflow import SCRIPTS, WorkflowTests as _Fixture

sys.path.insert(0, str(SCRIPTS))
import core


class Admission(unittest.TestCase):
    setUp, cli = _Fixture.setUp, _Fixture.cli

    def test_ambiguous_records(self):
        path = self.root/'record.json'
        for raw in [b'{"status":"blocked","status":"complete"}',
                    br'{"host":{"enabled":false,"\u0065nabled":true}}',
                    b'{"value":NaN}', b'{"value":1e999}', b'['*2000+b']'*2000]:
            path.write_bytes(raw)
            for read in (core.load, core.load_receipt):
                with self.subTest(read=read, prefix=raw[:30]), self.assertRaises(ValueError):
                    read(path)

    host = staticmethod(_Fixture.host)
    plan, step, observation = _Fixture.plan, _Fixture.step, _Fixture.observation

    def test_exact_provider_revision(self):
        action = self.host()
        action['before']['revision'] = 9007199254740992.0
        self.plan(action)

        def sample(enabled, revision):
            path = self.observation(enabled)
            raw = path.read_text().replace('"enabled":', '"revision":'+revision+',"enabled":')
            path.write_text(raw)
            return path

        changed = '9007199254740993.0'
        expected = '9007199254740992.0'
        denied = self.step(observed=sample(True,changed),ok=False)
        self.assertNotIn('dispatch_granted',denied.stdout)
        self.assertIn('dispatch_granted',self.step(observed=sample(True,expected)).stdout)
        self.step('reconcile',observed=sample(False,changed),ok=False)
        record = core.load_receipt(self.folder/'receipt.json')
        self.assertEqual((record['cursor'],record['observation_count']),(0,1))
        self.step('reconcile',observed=sample(False,expected))
        self.assertEqual(core.load_receipt(self.folder/'receipt.json')['status'],'complete')

    def test_schedule_writer_contention(self):
        observed = self.root/'task.json'
        args = ['--run',self.run,'--observed',observed]
        valid = '{"id":"test","title":"Test","enabled":true}'
        observed.write_text(valid)
        token = self.cli('schedules','preview',*args).stdout.split()[-1]
        def prepare(ok):
            return self.cli('schedules','prepare',*args,'--confirm',token,ok=ok)
        with core.file_lock(self.folder):
            prepare(False)
        observed.write_text(valid.replace('"enabled"', '"enabled":false,"enabled"'))
        prepare(False)
        self.assertFalse(list(self.folder.glob('schedule-*.json')))
        self.assertFalse((self.folder/'fence.json').exists())
        observed.write_text(valid)
        self.assertIn('Dispatch admission',prepare(True).stderr)
        self.assertNotIn('Dispatch admission',prepare(False).stderr)


del _Fixture
