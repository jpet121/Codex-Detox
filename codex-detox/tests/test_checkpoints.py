"""Measure actual progress writes and restart after an interrupted checkpoint."""
import io
import sys
import unittest
from contextlib import redirect_stdout
from types import SimpleNamespace
from unittest.mock import patch

import test_workflow as fixtures

sys.path.insert(0,str(fixtures.SCRIPTS))
import core
import workflow


class ProgressTests(unittest.TestCase):
    base = fixtures.WorkflowTests
    setUp,cli,edit,plan,rescan = base.setUp,base.cli,base.edit,base.plan,base.rescan
    host,observation,step = staticmethod(base.host),base.observation,base.step

    def measure(self,n):
        self.rescan()
        hosts = [dict(self.host(), id=str(i)) for i in range(n)]
        self.plan(*(self.edit(f'item{n}-{i}','create') for i in range(n)),*hosts)
        args = SimpleNamespace(confirm=self.token,approval_ref='fixture',retry_decision_ref=None,
                               command='next',observed=None)
        total = 0
        write=core._write_synced
        def measure(stream,data):
            nonlocal total
            total+=len(data)
            write(stream,data)
        with patch.object(core,'CONFIG',self.home/'.codex'),patch.object(core,'_write_synced',measure),redirect_stdout(io.StringIO()):
            for _ in range(n):
                workflow.execute(args,self.folder)
            for action in hosts:
                for enabled in (True,False):
                    args.command='next' if enabled else 'reconcile'
                    args.observed=self.observation(enabled,id=action['id'])
                    workflow.execute(args,self.folder)
        record=core.load_receipt(self.folder/'receipt.json')
        self.assertEqual(record['completed'],list(range(n*2)))
        self.assertEqual(record['status'],'complete')
        self.assertEqual(record['observation_count'],2*n)
        return total

    def test_progress_bytes(self):
        sizes=[self.measure(n) for n in (10,20)]
        print('Mixed progress total bytes 10+10 and 20+20',sizes)
        self.assertLess(sizes[1],2.5*sizes[0])

    def test_checkpoint_integrity(self):
        self.plan(*(self.edit(f'{i}.md','create') for i in range(3)))
        self.step()
        receipt=self.folder/'receipt.json'
        first=core.load_receipt(receipt)['steps'][0]
        self.assertIn(first['phase'],self.cli('detox','status','--run',self.run).stdout)
        snapshot=next((self.folder/'receipt-steps').glob('*.json'))
        data=snapshot.read_bytes()
        snapshot.write_bytes(b'{}')
        self.step(ok=False)
        self.assertFalse((self.project/'1.md').exists())
        snapshot.unlink()
        self.step(ok=False)
        self.assertFalse((self.project/'1.md').exists())
        snapshot.write_bytes(data)
        self.step()
        self.assertEqual(core.load_receipt(receipt)['steps'][0],first)

    def test_resume(self):
        self.plan(*(self.edit(f'{i}.md','create') for i in range(3)))
        self.step()
        receipt=self.folder/'receipt.json'
        prior=core.load_receipt(receipt)
        inject='workflow.save=fault(workflow.save,before="if value.get(\'cursor\')==2: os._exit(75)")'
        self.assertEqual(self.step(ok=False,inject=inject).returncode,75)
        current=core.load_receipt(receipt)
        self.assertEqual(current['steps'][0],prior['steps'][0])
        self.assertEqual(current['steps'][1]['phase'],'done')
        self.step()
        self.assertEqual(core.load_receipt(receipt)['completed'],[0,1])
        self.step('undo')
        self.assertEqual(core.load_receipt(receipt)['status'],'restored')
