"""Dispatch and receipt failure regressions, using synthetic host observations."""
import json
import sys
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

import test_workflow as fixtures

sys.path.insert(0, str(fixtures.SCRIPTS))
import core


class Dispatch(unittest.TestCase):
    base = fixtures.WorkflowTests
    setUp, cli, plan, step = base.setUp, base.cli, base.plan, base.step
    edit, observation = base.edit, base.observation
    host = staticmethod(base.host)

    def schedule(self, run, operation, task='task-1', ok=True):
        path = self.root/'schedule.json'
        args = ['--run',run,'--observed',path]
        value = dict(id=task,title='Review',enabled=True)
        path.write_text(json.dumps(value))
        token = self.cli('schedules','preview',*args).stdout.split()[-1]
        if operation=='verify':
            path.write_text(json.dumps(dict(value,enabled=False)))
        return self.cli('schedules',operation,*args,'--confirm',token,ok=ok)

    def other_run(self, name):
        other = self.root/name
        other.mkdir()
        return Path(self.cli('detox','scan','--project',other).stdout.strip()).parent.name

    def test_schedule_first(self):
        run = self.other_run('other')
        self.schedule(run,'prepare')
        self.plan(self.host())
        failure = self.step(observed=self.observation(True),ok=False)
        self.assertIn('Overlapping unfinished',failure.stderr)
        self.schedule(run,'verify')
        self.assertIn('dispatch_granted',self.step(observed=self.observation(True)).stdout)

    def test_generic_first(self):
        run = self.other_run('other')
        self.plan(self.host())
        self.step(observed=self.observation(True))
        failure = self.schedule(run,'prepare',ok=False)
        self.assertIn('Overlapping unfinished',failure.stderr)
        self.schedule(self.other_run('third'),'prepare','unrelated')
        self.step('reconcile',observed=self.observation(False))
        self.schedule(run,'prepare')

    def test_rejected_reconcile_does_not_consume_preflight(self):
        self.plan(self.edit(),self.edit('other.md'))
        self.step('reconcile',ok=False)
        (self.project/'other.md').write_text('External change')
        self.step(ok=False)
        self.assertEqual((self.project/'AGENTS.md').read_text(),'Original reviewed rule.\n')
        first=json.loads((self.folder/'plan.json').read_text())['actions'][0]
        self.assertFalse(Path(first['recovery']).exists())

    def test_decisions_belong_to_attempts(self):
        self.plan(self.host())
        expected={}
        for ref in ('A','B'):
            result=json.loads(self.step(observed=self.observation(True)).stdout)
            expected[result['attempt']]=ref
            self.step('reconcile',observed=self.observation(True),retry=ref)
        self.step(observed=self.observation(True))
        self.step('reconcile',observed=self.observation(None),retry='invalid')
        self.step(observed=self.observation(True),ok=False)
        self.step('reconcile',observed=self.observation(False))
        name=json.loads((self.folder/'receipt.json').read_text())['observation_head']
        actual={}
        while name:
            event=json.loads((self.folder/'receipt-observations'/name).read_text())
            value=event['observation']
            if 'retry_decision_ref' in value:
                actual[value['attempt']]=value['retry_decision_ref']
            name=event['previous']
        self.assertEqual(actual,expected)


class RecordCleanup(unittest.TestCase):
    def test_failures(self):
        with tempfile.TemporaryDirectory() as root:
            dest=Path(root).resolve()/'record.json'
            dest.write_bytes(b'prior')
            for obj,name in [(core,'_write_synced'),(core.os,'fsync'),(Path,'replace'),(core,'exclusive_move')]:
                with self.subTest(stage=name), patch.object(obj,name,side_effect=OSError('stop')):
                    for _ in range(2):
                        with self.assertRaisesRegex(OSError,'stop'):
                            core.save(dest,{},overwrite=name!='exclusive_move')
                        self.assertEqual(dest.read_bytes(),b'prior')
                        self.assertEqual(list(dest.parent.glob('.record-*')),[])

    def test_foreign_replacement(self):
        with tempfile.TemporaryDirectory() as root:
            dest=Path(root).resolve()/'record.json'
            def replace(temp, target):
                temp.rename(dest.parent/'aside')
                temp.write_bytes(b'foreign')
                raise OSError('stop')
            with patch.object(Path,'replace',replace), self.assertRaisesRegex(OSError,'identity changed'):
                core.save(dest,{})
            self.assertEqual(next(dest.parent.glob('.record-*')).read_bytes(),b'foreign')
