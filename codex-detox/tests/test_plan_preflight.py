"""Fault injection for mixed-plan completion and admission."""
import unittest
from pathlib import Path

import test_full_review as fixtures


class Flow(unittest.TestCase):
    base=fixtures.FullReview
    setUp,cli,step,plan=base.setUp,base.cli,base.step,base.plan
    read,pair,rescan,edit=base.read,base.pair,base.rescan,base.edit
    host,observation=staticmethod(base.host),base.observation

    def test_rejected_first_reconcile(self):
        self.plan(self.host())
        self.step('reconcile',ok=False)
        for name in ('receipt.json','fence.json'):
            self.assertFalse((self.folder/name).exists())
        self.assertFalse(list((self.home/'.codex/detox-locks').glob('*/active.json')))
        self.rescan()
        self.plan(self.edit())
        self.step()

    def test_failed_observation_retry(self):
        self.plan(self.host())
        self.step(observed=self.observation(True))
        before=self.read('receipt.json')
        path=self.observation(False)
        injection="""import observations
def fail(*args,**kwargs):
    raise OSError('fixture')
observations.save=fail"""
        self.step('reconcile',observed=path,ok=False,inject=injection)
        after=self.read('receipt.json')
        for key in ('steps','pending','observation_count','observation_head'):
            self.assertEqual(after[key],before[key])
        self.step('reconcile',observed=path)
        record=self.read('receipt.json')
        self.assertEqual(record['status'],'complete')
        self.assertEqual(record['observation_count'],2)

    def test_archive_before_create(self):
        self.pair('mixed')
        self.rescan()
        key,action=next(iter(self.read('audit.json')['actions'].items()))
        self.plan(dict(kind='archive',id=key,reason='duplicate'),self.edit('next.md','create'))
        self.step()
        Path(action['keep'],'SKILL.md').unlink()
        self.step(ok=False)
        self.assertFalse((self.project/'next.md').exists())
        self.step('undo')

    def test_pending_host_preserves_evidence(self):
        self.plan(self.edit(),self.host())
        self.step()
        self.step(observed=self.observation(True))
        (self.project/'AGENTS.md').write_text('drift')
        self.step('reconcile',observed=self.observation(False),ok=False)
        self.step(ok=False)
        record=self.read('receipt.json')
        self.assertEqual(record['observations'][0]['assessment'],'desired')
        self.assertEqual(record['status'],'blocked')
        self.assertEqual(record['completed'],[0,1])
        self.assertIsNone(record['pending'])

    def test_restore_drift(self):
        self.plan(self.edit(),self.edit('second.md'))
        self.step()
        self.step()
        injection=f"""from pathlib import Path
restore=workflow.undo_file
def change(action,*args):
    restore(action,*args)
    if Path(action['source']).name=='AGENTS.md':
        Path({str(self.project/'second.md')!r}).write_text('drift')
workflow.undo_file=change"""
        self.step('undo',ok=False,inject=injection)
        self.assertEqual(self.read('receipt.json')['status'],'blocked')
