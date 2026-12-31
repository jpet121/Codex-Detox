"""Bound Git scan work and check the monitor override in a disposable repository."""
import json
import os
from pathlib import Path
import subprocess
import sys
import tempfile
import time
import unittest
from unittest.mock import patch

sys.path.insert(0,str(Path(__file__).resolve().parents[1]/'scripts'))
import inventory
import test_workflow as workflow_fixture


class GitInventory(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name).resolve()
        self.git('init','-q')
        self.skills = self.root/'.agents/skills'
        self.skills.mkdir(parents=True)
        for name in ('tracked','head only','[literal]'):
            folder = self.skills/name
            folder.mkdir()
            (folder/'SKILL.md').write_text('fixture')
        self.git('add','.agents/skills/tracked','.agents/skills/head only')
        self.git('-c','user.name=Fixture','-c','user.email=fixture@example.invalid',
                 '-c','commit.gpgsign=false','commit','-qm','fixture')
        self.git('rm','-qr','--cached','.agents/skills/head only')

    def git(self,*args):
        subprocess.run(['git',*args],cwd=self.root,check=True,capture_output=True)

    def test_batch(self):
        for n in (10,100):
            for i in range(n-3):
                (self.skills/str(i)).mkdir(exist_ok=True)
            folders = list(self.skills.iterdir())
            start = time.perf_counter()
            with patch.object(inventory,'git_checked',wraps=inventory.git_checked) as calls:
                results = inventory.scan_ownership(folders)
            print('Git batch',n,'calls',calls.call_count,'elapsed ms',round((time.perf_counter()-start)*1000,2))
            self.assertEqual(calls.call_count,4)
            for folder in folders:
                reason,meta = results[folder]
                if folder.name=='tracked':
                    self.assertTrue(reason.startswith('Git tracks'))
                elif folder.name=='head only':
                    self.assertTrue(reason.startswith('HEAD contains'))
                else:
                    self.assertEqual((reason,meta),('',self.root/'.git'))
        self.git('--literal-pathspecs','add','.agents/skills/[literal]')
        self.assertIn('Git tracks',inventory.ownership(self.skills/'[literal]')[0])
        with patch.object(inventory,'git_checked',side_effect=OSError()):
            self.assertTrue(all(reason and not meta for reason,meta in inventory.scan_ownership(folders).values()))

    def test_monitor(self):
        # An intentionally absent monitor lets Git Trace2 record attempted
        # launches without running any helper. The control validates tracing.
        sentinel = 'detox-absent-monitor-10'
        self.git('config','core.fsmonitor',str(self.root/sentinel))
        real_run = subprocess.run
        def traced(args,**kwargs):
            trace = self.root/'trace.json'
            trace.unlink(missing_ok=True)
            kwargs.setdefault('env',os.environ.copy())['GIT_TRACE2_EVENT']=str(trace)
            result = real_run(args,**kwargs)
            events = [json.loads(line) for line in trace.read_bytes().splitlines()]
            probes = [e for e in events if e['event']=='child_start' and sentinel in str(e.get('argv'))]
            attempts.append(len(probes))
            return result
        attempts=[]
        old = ['git','--no-optional-locks','--literal-pathspecs','-C',str(self.root)]
        for command in (['status','--porcelain'],['ls-files','--cached','-z','--','.agents/skills/[literal]'],
                        ['rev-parse','--verify','-q','HEAD'],['ls-tree','-z','HEAD','--','.agents/skills/[literal]'],
                        ['rev-parse','--absolute-git-dir']):
            traced(old+command,capture_output=True,check=True)
        print('Monitor attempts control, old ls-files, rev-parse, ls-tree, git-dir',attempts)
        self.assertGreater(attempts[0],0)
        attempts.clear()
        with patch.object(inventory.subprocess,'run',traced):
            results=inventory.scan_ownership(list(self.skills.iterdir()))
        print('Monitor attempts with override',attempts)
        self.assertEqual(attempts,[0]*4)
        self.assertIn('Git tracks',results[self.skills/'tracked'][0])


class GitScope(unittest.TestCase):
    base = workflow_fixture.WorkflowTests
    setUp,cli,rescan,edit,plan,step = base.setUp,base.cli,base.rescan,base.edit,base.plan,base.step

    def test_metadata_project_root(self):
        ordinary = self.project
        hooks = ordinary/'.git/hooks'
        hooks.mkdir(parents=True)
        for self.project in (hooks.parent,hooks):
            self.rescan()
            for kind in ('edit','create'):
                spec = self.root/'scope.json'
                action = self.edit(kind+'.txt',kind)
                spec.write_text(json.dumps(dict(actions=[action],comments=[])))
                result = self.cli('workflow','preview','--run',self.run,'--spec',spec,ok=False)
                self.assertIn('outside Git metadata',result.stderr)
                self.assertFalse((self.folder/'plan.json').exists())
                self.assertFalse(list(self.project.glob('.codex-detox-recovery-*')))
        self.project = ordinary/'normal'
        self.project.mkdir()
        self.rescan()
        self.plan(self.edit('new.txt','create'))
        self.step()
        self.step('undo')
