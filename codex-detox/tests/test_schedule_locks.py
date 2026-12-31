"""Schedule visibility and workflow target lock costs."""
import json
import sys
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

import test_workflow as fixture

sys.path.insert(0,str(fixture.SCRIPTS))
import core


class ScheduleStatus(unittest.TestCase):
    setUp, cli = fixture.WorkflowTests.setUp, fixture.WorkflowTests.cli

    def test_schedule_without_fence(self):
        path = self.root/'observed.json'
        args = ['--run',self.run,'--observed',path]
        task = dict(id='task',title='fixture',enabled=True)
        path.write_text(json.dumps(task))
        token = self.cli('schedules','preview',*args).stdout.split()[-1]
        for operation,enabled,status in [
                ('prepare',True,'pause-pending'),('verify',False,'paused'),
                ('prepare-undo',False,'resume-pending'),('verify-undo',True,'resumed')]:
            path.write_text(json.dumps(dict(task,enabled=enabled)))
            receipt = Path(self.cli('schedules',operation,*args,'--confirm',token).stdout.strip())
            (self.folder/'fence.json').unlink()
            head = json.loads(receipt.read_bytes())['observation_head']
            for flags in ([],['--summary']):
                output = self.cli('detox','status','--run',self.run,*flags).stdout
                for value in [receipt.name,head,status]:
                    self.assertIn(value,output)
        receipt.rename(self.folder/('schedule-'+'0'*64+'.json'))
        self.cli('detox','status','--run',self.run,ok=False)


class ProgressLocks(unittest.TestCase):
    def measure(self,n):
        with tempfile.TemporaryDirectory() as tmp, patch.object(core,'CONFIG',Path(tmp).resolve()):
            root = core.CONFIG
            actions = [dict(kind='host',provider='test',id=str(i)) for i in range(n)]
            actions += [dict(kind='create',source=str(root/str(i))) for i in range(n)]
            targets = [root,*core.action_targets(actions,dependencies=True)]
            receipt = root/'receipt.json'
            marker = root/'fence.json'
            token = core.digest(actions)
            record = dict(status='ready',plan_hash=token,cursor=0,steps=[{} for _ in actions])
            core.save(receipt,record)
            with patch.object(core,'file_lock',wraps=core.file_lock) as locks, \
                    patch.object(core,'load',wraps=core.load) as reads:
                for i in range(3*n):
                    record['cursor'] = i//2 if i<2*n else i-n
                    core.save(receipt,record)
                    with core.mutation_scope(receipt,targets,progress=True,plan_token=token) as reserve:
                        reserve()
                        core.save(marker,dict(receipt=str(receipt),reserved_plan=token))
                counts = locks.call_count,sum(c.args[0].name=='active.json' for c in reads.call_args_list)
            self.assertGreaterEqual(counts[0],2*len(targets))
            with self.assertRaisesRegex(ValueError,'Overlapping unfinished'):
                with core.mutation_scope(root/'other',[root/'different',targets[-1]]):
                    self.fail()
            return counts

    def test_near_linear_coordination(self):
        small,large = self.measure(10),self.measure(20)
        for a,b in zip(small,large):
            self.assertLess(b,2.5*a)
        print('Target locks and pointer reads',small,large)
