"""Interrupted reservation, dispatch retry and checkpoint expansion boundaries."""
import json
import unittest
import time
from types import SimpleNamespace
from unittest.mock import patch

import test_dispatch as fixture
import core
import workflow
import progress


class History(unittest.TestCase):
    base=fixture.Dispatch
    setUp,cli,plan,step=base.setUp,base.cli,base.plan,base.step
    edit,observation,schedule,other_run=base.edit,base.observation,base.schedule,base.other_run
    host=staticmethod(base.host)

    def test_retry_summary(self):
        self.plan(self.edit('first','create'),self.host(),self.edit('third','create'))
        self.step()
        path=self.folder/'receipt.json'
        self.step(ok=False,observed=self.observation(True,observed_at='2001-01-01T00:00:00+00:00'))
        self.assertEqual(core.load_receipt(path)['skipped'],[2])
        result=self.step(observed=self.observation(True))
        self.assertTrue(json.loads(result.stdout)['dispatch_granted'])
        record=core.load_receipt(path)
        self.assertEqual((record['pending'],record['skipped']),(1,[]))
        self.assertNotIn('error',record)
        summary=self.cli('detox','status','--run',self.run,'--summary').stdout
        self.assertIn("pending/error fields ['pending']",summary)
        self.assertNotIn('dispatch_granted',self.step(ok=False,observed=self.observation(True)).stdout)

    def test_interrupted_new_schedule(self):
        path=self.root/'schedule.json'
        value=dict(id='task-1',title='Review',enabled=True)
        path.write_text(json.dumps(value))
        args=['--run',self.run,'--observed',path]
        token=self.cli('schedules','preview',*args).stdout.split()[-1]
        inject="""import schedules
schedules.save=fault(schedules.save,after="os._exit(75)")
schedules.main()
os._exit(1)"""
        result=self.cli('schedules','prepare',*args,'--confirm',token,ok=False,inject=inject)
        self.assertEqual(result.returncode,75)
        receipt=next(self.folder.glob('schedule-*.json'))
        saved=receipt.read_bytes()
        self.assertEqual(json.loads(saved)['observation_count'],0)
        result=self.schedule(self.run,'verify',ok=False)
        self.assertNotIn('Dispatch admission',result.stderr)
        self.assertEqual(saved,receipt.read_bytes())
        self.assertFalse((self.folder/'fence.json').exists())
        self.assertFalse(list((self.home/'.codex/detox-locks').glob('*/active.json')))
        self.schedule(self.other_run('other'),'prepare')

    def test_pending_schedule(self):
        self.schedule(self.run,'prepare')
        path=self.root/'schedule.json'
        args=['--run',self.run,'--observed',path]
        token=self.cli('schedules','preview',*args).stdout.split()[-1]
        self.cli('schedules','verify',*args,'--confirm',token,ok=False)
        other=self.other_run('other')
        self.schedule(other,'prepare',ok=False)
        self.schedule(self.run,'verify')
        self.schedule(other,'prepare')

    def test_checkpoint_reads(self):
        for n,remaining in ((n,r) for n in (20,40,80) for r in (2,1)):
            folder=self.root/f'{n}-{remaining}'
            folder.mkdir()
            receipt=folder/'receipt.json'
            actions=[dict(self.host(),id=f'{n}-{i}') for i in range(n)]
            plan=dict(actions=actions,project=str(folder),format='codex-detox-plan-v3')
            token=core.digest(plan)
            core.save(folder/'plan.json',plan)
            k=n-remaining
            record=progress.Progress(status='ready',format=plan['format'],plan_hash=token,cursor=k,
                    observation_storage='files-v1',completed=list(range(k)),steps=[dict(phase='done') for _ in range(k)]+[{} for _ in range(remaining)])
            record.page_size=1  # Exercise existing single-step checkpoints.
            core.save(receipt,record)
            args=SimpleNamespace(command='next',confirm=token,approval_ref=None,retry_decision_ref=None,observed=None)
            with patch.object(core,'CONFIG',folder/'private'),patch.object(workflow,'advance') as advance:
                workflow.execute(args,folder)
                elapsed=[]
                for _ in range(3):
                    with patch.object(progress,'load',wraps=progress.load) as reads, patch.object(core,'file_lock',wraps=core.file_lock) as locks:
                        start=time.perf_counter()
                        workflow.execute(args,folder)
                        elapsed.append(round((time.perf_counter()-start)*1000,2))
                        self.assertEqual(reads.call_count,k)
                        self.assertEqual(advance.call_args.args[2],record)
                        if remaining==1:
                            self.assertGreaterEqual(locks.call_count,2*n+1)
                print('Single-step checkpoint reads per invocation',k,'elapsed ms',elapsed)
                next((folder/'receipt-steps').iterdir()).write_text('{}')
                with self.assertRaises((ValueError,KeyError)):
                    workflow.execute(args,folder)
