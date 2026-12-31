"""Recovery and protected backup boundaries."""
import os
import unittest
from pathlib import Path

import test_full_review as fixtures
from local_ops import check_operation, prepare_local


class Recovery(unittest.TestCase):
    base = fixtures.FullReview
    setUp, cli, read, rescan = base.setUp, base.cli, base.read, base.rescan
    pair, plan, step, edit = base.pair, base.plan, base.step, base.edit

    def test_backup_protection(self):
        for name, declared in [('Codex-Detox','alias'),('other','codex-detox')]:
            source = self.pair(name,body=f'---\nname: {declared}\n---\n')
            spec = dict(kind='skill_backup',source=str(source),reason='fixture',
                        confirmed_scope=str(source.parent),dependency_reviewed=True,evidence=['fixture'])
            with self.assertRaisesRegex(ValueError,'executing kit'):
                prepare_local(spec,self.project,self.folder,0)
            with self.assertRaisesRegex(ValueError,'executing kit'):
                check_operation(dict(spec,recovery=str(self.project/'unused')),self.project)

    def test_damaged_capture_blocks_before_move(self):
        action = self.edit()
        self.plan(action)
        self.step()
        live = Path(action['source'])
        recovery = Path(self.read('receipt.json')['steps'][0]['recovery'])
        captured = recovery/'captured'
        for damage in ('changed','missing'):
            if damage=='changed':
                captured.write_bytes(b'drift')
            else:
                captured.unlink()
            files = {p:p.read_bytes() for p in recovery.iterdir()}
            for _ in range(2):
                self.step('undo',ok=False)
                self.assertEqual(live.read_text(),'New reviewed rule.\n')
                self.assertEqual({p:p.read_bytes() for p in recovery.iterdir()},files)

    @unittest.skipIf(os.name=='nt','POSIX permissions')
    def test_interrupted_mode(self):
        for name,mode in [('create',None),('private',0o600),('script',0o755)]:
            self.project = self.root/name
            self.project.mkdir()
            self.rescan()
            action = self.edit('rule','edit' if mode else 'create')
            live = Path(action['source'])
            if mode:
                live.chmod(mode)
            self.plan(action)
            injection = """from pathlib import Path
os.umask(0o022)
chmod = os.chmod
def stop(path,*args,**kwargs):
    if Path(path).name=='proposed':
        os._exit(76)
    chmod(path,*args,**kwargs)
os.chmod = stop"""
            self.assertEqual(self.step(ok=False,inject=injection).returncode,76)
            proposal = Path(self.read('receipt.json')['steps'][0]['recovery'])/'proposed'
            self.assertEqual(proposal.stat().st_mode & 0o777,0o600)
            proposal.chmod(0o644)
            self.assertIn('Unexpected proposal permissions',self.step(ok=False).stderr)
            self.assertEqual(live.exists(),bool(mode))
            proposal.chmod(mode or 0o600)
            self.step()
            self.assertEqual(live.stat().st_mode & 0o777,mode or 0o600)
            self.step('undo')
