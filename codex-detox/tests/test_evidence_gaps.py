"""Cases where missing evidence or an earlier verification blocks progress."""
import unittest
from pathlib import Path

import test_full_review as fixtures
import core


class WorkflowBoundaries(unittest.TestCase):
    base=fixtures.FullReview
    setUp,cli,step,plan=base.setUp,base.cli,base.step,base.plan
    edit,observation=base.edit,base.observation
    host=staticmethod(base.host)

    def test_undo_requires_execution_receipt(self):
        action=self.edit()
        self.plan(action)
        self.step()
        receipt=self.folder/'receipt.json'
        saved=self.folder/'aside'
        receipt.rename(saved)
        def state():
            return {p:p.read_bytes() for root in (self.project,self.home/'.codex/detox-locks')
                    for p in root.rglob('*') if p.is_file() and p.name!='operation.lock'}
        before=state()
        self.assertIn('Missing execution receipt',self.step('undo',ok=False).stderr)
        self.assertFalse(receipt.exists())
        self.assertEqual(state(),before)
        saved.rename(receipt)
        self.step('undo')
        self.assertEqual(Path(action['source']).read_text(),'Original reviewed rule.\n')

    def test_verification_after_host(self):
        self.plan(self.edit(),self.host(),self.edit('later','create'))
        self.step()
        self.step(observed=self.observation(True))
        path=self.project/'AGENTS.md'
        original=path.read_bytes()
        path.write_bytes(b'changed')
        self.step('reconcile',observed=self.observation(False),ok=False)
        receipt=self.folder/'receipt.json'
        record=core.load_receipt(receipt)
        self.assertEqual((record['status'],record['verification_failure']),('blocked',0))
        self.assertEqual((record['completed'],record['skipped']),([0,1],[2]))
        self.assertFalse((self.project/'later').exists())
        self.assertNotIn("dispatch_granted",self.step(ok=False).stdout)
        path.write_bytes(original)
        self.step()
        final=core.load_receipt(receipt)
        self.assertEqual((final['status'],final['skipped']),('complete',[]))
        self.assertNotIn('verification_failure',final)
        self.assertEqual(final['observation_count'],record['observation_count'])
