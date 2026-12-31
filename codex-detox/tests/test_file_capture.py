"""Check capture prerequisites, scoped identity reuse and undo progress."""
import unittest
from pathlib import Path
from unittest.mock import patch

import test_full_review as fixtures
import test_workflow
import local_ops
import workflow


class Capture(unittest.TestCase):
    base = fixtures.FullReview
    setUp, cli, read = base.setUp, base.cli, base.read
    plan, step, edit = base.plan, base.step, base.edit

    def interrupt(self):
        action = self.edit()
        self.plan(action)
        stop = test_workflow.WorkflowTests.interrupted_move(before=True)
        self.assertEqual(self.step(ok=False, inject=stop).returncode,75)
        return Path(action['source']), Path(self.read('receipt.json')['steps'][0]['recovery'])

    @staticmethod
    def drift(phase, name):
        return f"""from pathlib import Path
save=local_ops.save
def change(path,record):
    save(path,record)
    step=record['steps'][0]
    if step.get('phase')=={phase!r}:
        file=Path(step['recovery'])/{name!r}
        file.unlink()
        file.write_bytes(b'foreign')
local_ops.save=change"""

    def test_missing_or_changed_proposal(self):
        live,recovery=self.interrupt()
        proposed=recovery/'proposed'
        original=live.stat().st_ino,live.read_bytes()
        snapshot=(recovery/'snapshot').read_bytes()
        for change in ('save','changed','missing'):
            if change=='missing':
                proposed.unlink()
            for attempt in range(2):
                inject=self.drift('capturing','proposed') if change=='save' and not attempt else ''
                self.step(ok=False,inject=inject)
                self.assertEqual(original,(live.stat().st_ino,live.read_bytes()))
                self.assertFalse((recovery/'captured').exists())
                self.assertEqual((recovery/'snapshot').read_bytes(),snapshot)
                self.assertEqual(proposed.read_bytes() if proposed.exists() else None,
                                 None if change=='missing' else b'foreign')

    def test_changed_capture_during_restore(self):
        live,recovery=self.interrupt()
        self.step()
        published=live.read_bytes()
        for attempt in range(2):
            self.step('undo',ok=False,inject='' if attempt else self.drift('undo-restoring-captured','captured'))
            self.assertFalse(live.exists())
            self.assertEqual((recovery/'captured').read_bytes(),b'foreign')
            self.assertEqual((recovery/'undo-published').read_bytes(),published)
            self.assertEqual(self.read('receipt.json')['status'],'blocked')

    def test_undo_completion_survives_exit(self):
        live,recovery=self.interrupt()
        initial=live.read_bytes()
        self.step()
        stop="""finish=local_ops.finish_undo
def exit_after(*args):
    finish(*args)
    os._exit(75)
local_ops.finish_undo=exit_after"""
        self.assertEqual(self.step('undo',ok=False,inject=stop).returncode,75)
        step=self.read('receipt.json')['steps'][0]
        self.assertTrue(step['undone'])
        self.step('undo')
        self.assertEqual(self.read('receipt.json')['steps'][0],step)
        self.assertEqual(live.read_bytes(),initial)

    def test_prefix_reads(self):
        actions,steps=[],[]
        for i in range(40):
            source=self.project/f'item{i:02}'
            source.write_bytes(b'current')
            recovery=self.root/f'r{i}'
            recovery.mkdir()
            captured=recovery/'captured'
            captured.write_bytes(b'initial')
            actions.append(dict(kind='edit',source=str(source),before=local_ops.file_identity(captured),recovery=str(recovery)))
            steps.append(dict(proposed_identity=local_ops.file_identity(source)))
        original=local_ops.file_identity
        for count in (10,20,40):
            with patch.object(local_ops,'file_identity',wraps=original) as reads:
                for n in range(count):
                    workflow.verify_locals(dict(actions=actions),dict(completed=range(n),steps=steps))
                self.assertEqual(sum(c.args[0].parent==self.project for c in reads.call_args_list),count*(count-1)//2)
        action,step=actions[0],steps[0]
        with patch.object(local_ops,'file_identity',side_effect=OSError('unreadable')) as reads:
            state=local_ops.file_state(action,step)
            self.assertEqual(reads.call_count,2)
            self.assertTrue(state['published'].startswith('unverified'))
        Path(action['source']).write_bytes(b'other')
        self.assertEqual(local_ops.file_state(action,step)['published'],'changed')
        Path(action['source']).unlink()
        self.assertEqual(local_ops.file_state(action,step)['published'],'absent')
