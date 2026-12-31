"""Verify old and grouped workflow records, including interrupted publication."""
import unittest
from pathlib import Path
from unittest.mock import patch

import test_checkpoints as fixture
import core
import progress


class Storage(unittest.TestCase):
    base = fixture.ProgressTests
    setUp,cli,plan,edit,step,host,observation = (base.setUp,base.cli,base.plan,base.edit,base.step,
                                               staticmethod(base.host),base.observation)

    def test_seal_after_legacy(self):
        receipt = self.folder/'receipt.json'
        steps = [dict(phase='done',label=i) for i in range(7)] + [{},{}]
        old = progress.Progress(plan_hash='bound',steps=steps,completed=list(range(7)),cursor=7,status='ready')
        old.page_size = 1
        core.save(receipt,old)
        record = core.load_receipt(receipt)
        self.assertEqual(record,old)
        record['steps'][7] = dict(phase='done',label=7)
        record['completed'].append(7)
        record['cursor'] = 8
        with patch.object(Path,'replace',side_effect=OSError('interrupted')),self.assertRaises(OSError):
            core.save(receipt,record)
        self.assertEqual(core.load_receipt(receipt),old)
        core.save(receipt,record)
        with patch.object(progress,'load',wraps=progress.load) as reads:
            self.assertEqual(core.load_receipt(receipt),record)
            self.assertEqual(reads.call_count,1)

    def test_damaged_page_blocks_dispatch(self):
        self.plan(*(self.edit(f'{i}.md','create') for i in range(8)),self.host())
        for _ in range(8):
            self.step()
        receipt = self.folder/'receipt.json'
        head = core.load(receipt)['step_checkpoint']['head']
        path = self.folder/'receipt-steps'/(head+'.json')
        page = core.load(path)
        self.assertEqual(len(page['steps']),8)
        page['steps'].reverse()
        core.save(path,page)
        original = receipt.read_bytes()
        result = self.step(ok=False,observed=self.observation(True))
        self.assertNotIn('dispatch_granted',result.stdout)
        self.assertEqual(receipt.read_bytes(),original)
