"""Archive approvals before and after durable move intent."""
import json
import unittest
from pathlib import Path

import test_full_review as fixtures


class ApprovalBoundary(unittest.TestCase):
    base = fixtures.FullReview
    setUp, cli, read, rescan = base.setUp, base.cli, base.read, base.rescan
    pair, annotate = base.pair, base.annotate

    def approval(self, payload):
        self.selection = self.root/'selection.json'
        self.selection.write_text(json.dumps(payload))
        args = ['--run',self.run,'--selection',self.selection]
        self.token = self.cli('detox','preview',*args).stdout.split()[-1]
        return ['detox','apply',*args,'--confirm',self.token]

    def test_ready_is_not_started(self):
        source = self.pair('untouched')
        self.rescan()
        args = self.approval(dict(run=self.run, ids=list(self.read('audit.json')['actions'])))
        result = self.cli(*args,ok=False,inject='journal.save=fault(journal.save,after="os._exit(77)")')
        self.assertEqual(result.returncode,77)
        self.assertEqual(self.read('receipt.json')['status'],'ready')
        self.annotate()
        self.cli(*args,ok=False)
        self.assertTrue(source.exists())

    def test_resume_original_rich_review(self):
        paths = [self.pair(name) for name in ('first','second')]
        self.rescan()
        ids = list(self.read('audit.json')['actions'])
        payload = dict(format='codex-detox-review-v2',run=self.run,
                       findings_revision=self.read('findings.json')['revision'],
                       purpose='review-selection',approval=None,
                       items=[dict(id=i,action='Archive project copy') for i in ids],
                       comments=[dict(id=ids[0],text='original')])
        args = self.approval(payload)
        result = self.cli(*args,ok=False,inject='journal.safe_rename=fault(journal.safe_rename,after="os._exit(78)")')
        self.assertEqual(result.returncode,78)
        self.annotate()
        for changes in (dict(comments=[]),dict(items=payload['items'][1:])):
            self.selection.write_text(json.dumps(dict(payload,**changes)))
            self.cli(*args,ok=False)
        self.assertEqual(sum(p.exists() for p in paths),1)
        self.selection.write_text(json.dumps(payload))
        self.cli(*args)
        self.assertFalse(any(p.exists() for p in paths))
        self.cli('detox','undo','--run',self.run,'--confirm',self.token)
        self.assertTrue(all(p.exists() for p in paths))
