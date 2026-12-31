"""Cost and recovery gates for versioned workflow records."""
import io
import json
import sys
import time
import unittest
from contextlib import redirect_stdout
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch

import test_workflow as fixtures

sys.path.insert(0,str(fixtures.SCRIPTS))
import core
import workflow


class StableProgress(unittest.TestCase):
    base = fixtures.WorkflowTests
    setUp,cli,edit,plan,rescan = base.setUp,base.cli,base.edit,base.plan,base.rescan
    host,observation,step = staticmethod(base.host),base.observation,base.step
    interrupted_move = staticmethod(base.interrupted_move)

    def args(self):
        return SimpleNamespace(command='next',observed=None,confirm=self.token,
                               approval_ref='fixture',retry_decision_ref=None)

    def test_reverse_bytes(self):
        sizes=[]
        for n in (20,40,80):
            self.rescan()
            self.plan(*(self.edit(f'edit-{n}-{i:02}.md') for i in range(n)))
            args=self.args()
            total=0
            write=core._write_synced
            def count(stream,data):
                nonlocal total
                total+=len(data)
                write(stream,data)
            with patch.object(core,'CONFIG',self.home/'.codex'), redirect_stdout(io.StringIO()):
                for _ in range(n):
                    workflow.execute(args,self.folder)
                args.command='undo'
                start=time.perf_counter()
                with patch.object(core,'_write_synced',count):
                    workflow.execute(args,self.folder)
            print('Reverse writes',n,total,'elapsed',round(time.perf_counter()-start,4))
            sizes.append(total)
            self.assertEqual(core.load_receipt(self.folder/'receipt.json')['status'],'restored')
            for i in range(n):
                self.assertEqual((self.project/f'edit-{n}-{i:02}.md').read_text(),'Original reviewed rule.\n')
        for a,b in zip(sizes,sizes[1:]):
            self.assertLess(b,2.5*a)

    def test_reverse_moves(self):
        for before in (True,False):
            for cond in ("dst.name=='undo-published'","src.name=='captured'"):
                self.rescan()
                self.plan(*(self.edit(f'{i}.md') for i in range(3)))
                for _ in range(3):
                    self.step()
                fault=self.interrupted_move(cond,before=before)
                self.assertEqual(self.step('undo',ok=False,inject=fault).returncode,75)
                receipt=self.folder/'receipt.json'
                marker=core.load(receipt)['step_checkpoint']
                head=self.folder/'receipt-steps'/(marker['reverse']+'.json')
                data=head.read_bytes()
                head.write_bytes(b'{}')
                self.step('undo',ok=False)
                head.write_bytes(data)
                self.step('undo')
                self.assertTrue(all(s['undone'] for s in core.load_receipt(receipt)['steps']))
                for i in range(3):
                    self.assertEqual((self.project/f'{i}.md').read_text(),'Original reviewed rule.\n')

    def large_edit(self,name):
        edit=self.edit(name)
        Path(edit['proposed_file']).write_text('x'*4096+name)
        return edit

    def test_manifest_integrity(self):
        self.plan(self.large_edit('a'),self.large_edit('b'))
        path=self.folder/'plan.json'
        plan=core.load(path)
        expanded=dict(plan,actions=[workflow.expanded(self.folder,a) for a in plan['actions']])
        self.assertEqual(core.digest(workflow.manifest(expanded)[0]),self.token)
        snapshot=workflow.snapshot_path(self.folder,plan['actions'][1]['snapshot_hash'])
        data=snapshot.read_bytes()
        snapshot.write_bytes(b'{}')
        self.step(ok=False)
        self.assertTrue((self.project/'a').read_text().startswith('Original'))
        snapshot.write_bytes(data)
        self.step()
        core.save(path,dict(plan,comments=[]))
        self.step(ok=False)
        core.save(path,plan)
        snapshot.write_bytes(b'{}')
        self.step(ok=False)
        self.assertTrue((self.project/'b').read_text().startswith('Original'))
        snapshot.write_bytes(data)
        self.step()
        self.step('undo')

    def test_legacy_inline_multi_edit(self):
        self.plan(self.large_edit('a'),self.large_edit('b'))
        path=self.folder/'plan.json'
        plan=core.load(path)
        plan['format']='codex-detox-plan-v3'
        for index,action in enumerate(plan['actions']):
            item=workflow.expanded(self.folder,action)
            workflow.snapshot_path(self.folder,item.pop('snapshot_hash')).unlink()
            plan['actions'][index]=item
        core.save(path,plan)
        self.token=core.digest(plan)
        self.step()
        self.step()
        self.step('undo')
        for name in ('a','b'):
            self.assertEqual((self.project/name).read_text(),'Original reviewed rule.\n')

    def test_plan_cost(self):
        for n in (10,20):
            self.rescan()
            hosts=[dict(self.host(),id=str(i)) for i in range(n)]
            self.plan(*(self.large_edit(f'{n}-{i}') for i in range(n)),*hosts)
            path=self.folder/'plan.json'
            plan=core.load(path)
            legacy=dict(plan,format='codex-detox-plan-v3',actions=[workflow.expanded(self.folder,a) for a in plan['actions']])
            for action in legacy['actions']:
                action.pop('snapshot_hash', None)
            args=self.args()
            read,write=core.read_bytes,core._write_synced
            reads=[]
            written=0
            def measure(path,*a,**kw):
                data=read(path,*a,**kw)
                if path.name=='plan.json' or path.parent.name=='plan-snapshots':
                    reads.append(data)
                return data
            def count(stream,data):
                nonlocal written
                written+=len(data)
                write(stream,data)
            with patch.object(core,'CONFIG',self.home/'.codex'), patch.object(core,'read_bytes',measure), patch.object(core,'_write_synced',count),redirect_stdout(io.StringIO()):
                for i in range(n):
                    workflow.execute(args,self.folder)
                    self.assertEqual(core.load_receipt(self.folder/'receipt.json')['cursor'],i+1)
                for action in hosts:
                    for enabled in (True,False):
                        args.command='next' if enabled else 'reconcile'
                        args.observed=self.observation(enabled,id=action['id'])
                        workflow.execute(args,self.folder)
            self.assertEqual(core.load_receipt(self.folder/'receipt.json')['status'],'complete')
            baseline=[core.record_bytes(legacy)]*(3*n)
            self.assertEqual(len(reads),5*n)
            self.assertLess(sum(map(len,reads)),sum(map(len,baseline)))
            print('Mixed',n,'synced bytes',written)
            for name,items in [('legacy model',baseline),('manifest',reads)]:
                hashed=sum(len(json.dumps(json.loads(raw),sort_keys=True).encode()) for raw in items)
                times=[]
                for _ in range(3):
                    start=time.perf_counter()
                    for raw in items:
                        core.digest(json.loads(raw))
                    times.append(round(time.perf_counter()-start,5))
                print(name,'reads',len(items),'bytes',sum(map(len,items)),'digest bytes',hashed,'parse+hash seconds',times)
