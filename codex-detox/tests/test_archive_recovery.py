"""Interruption, substituted recovery directories and final archive drift."""
import json
import unittest
from pathlib import Path

import test_full_review as fixtures
import test_workflow


class RecoveryChecks(unittest.TestCase):
    base = fixtures.FullReview
    setUp, cli, read, rescan = base.setUp, base.cli, base.read, base.rescan
    pair, plan, step, edit = base.pair, base.plan, base.step, base.edit

    def interrupted(self, undo, substitute):
        action = self.edit()
        live = Path(action['source'])
        self.plan(action)
        if undo:
            self.step()
        command = 'undo' if undo else 'next'
        stop = test_workflow.WorkflowTests.interrupted_move(before=substitute)
        self.assertEqual(self.step(command,ok=False,inject=stop).returncode,75)
        recovery = Path(self.read('receipt.json')['steps'][0]['recovery'])
        if substitute:
            original = self.root/'aside'
            recovery.rename(original)
            recovery.mkdir()
            name = 'captured' if undo else 'proposed'
            (original/name).rename(recovery/name)
        else:
            name = 'undo-published' if undo else 'captured'
            (recovery/name).write_bytes(b'foreign')
        def contents():
            return {p:p.read_bytes() for p in [live,*recovery.iterdir()] if p.exists()}
        before = contents()
        self.step(command,ok=False)
        self.assertEqual(contents(),before)
        self.assertEqual(self.read('receipt.json')['status'],'blocked')

    def test_changed_capture(self):
        self.interrupted(False,False)

    def test_changed_undo_capture(self):
        self.interrupted(True,False)

    def test_substitute(self):
        self.interrupted(False,True)

    def test_undo_substitute(self):
        self.interrupted(True,True)

    def archive_drift(self,undo):
        for name in ('first','second'):
            self.pair(name)
        self.rescan()
        actions = self.read('audit.json')['actions']
        ids = list(actions)
        selection = self.root/'selection.json'
        selection.write_text(json.dumps(dict(run=self.run,ids=ids)))
        args = ['--run',self.run,'--selection',selection]
        token = self.cli('detox','preview',*args).stdout.split()[-1]
        apply = ['detox','apply',*args,'--confirm',token]
        restore = ['detox','undo','--run',self.run,'--confirm',token]
        if undo:
            self.cli(*apply)
        target = actions[ids[1]]['source'] if undo else actions[ids[0]]['keep']
        last = actions[ids[0]]['backup'] if undo else actions[ids[1]]['source']
        change = f"if src == Path({last!r}): (Path({target!r})/'SKILL.md').write_text('drift')"
        self.cli(*(restore if undo else apply),ok=False,
                 inject=f'journal.safe_rename=fault(journal.safe_rename,after={change!r})')
        receipt = self.read('receipt.json')
        self.assertEqual(receipt['status'],'blocked')
        self.assertEqual(receipt['completed'],ids)
        if undo:
            self.assertEqual(receipt['restored'],ids[::-1])
        else:
            self.cli(*restore)

    def test_archive_drift(self):
        self.archive_drift(False)

    def test_restore_drift(self):
        self.archive_drift(True)
