"""File publication intent, explicit paths and backup preflight."""
import json
import unittest
from pathlib import Path
from unittest.mock import patch

import test_full_review as fixtures
import local_ops
import journal


class LocalChecks(unittest.TestCase):
    base=fixtures.FullReview
    setUp,cli,read=base.setUp,base.cli,base.read
    pair,plan,step,edit=base.pair,base.plan,base.step,base.edit

    def publication_change(self,kind,name):
        action=self.edit('rule.md',kind)
        self.plan(action)
        inject="""from pathlib import Path
save=local_ops.save
def change(path,record):
    save(path,record)
    step=record['steps'][0]
    if step.get('phase')=='publishing':
        (Path(step['recovery'])/name).write_bytes(b'foreign')
local_ops.save=change"""
        self.step(ok=False,inject='name='+repr(name)+'\n'+inject)
        recovery=Path(self.read('receipt.json')['steps'][0]['recovery'])
        self.step(ok=False)
        self.assertFalse(Path(action['source']).exists())
        self.assertEqual((recovery/name).read_bytes(),b'foreign')
        self.assertTrue((recovery/'proposed').is_file())

    def test_proposal_changed_during_save(self):
        self.publication_change('create','proposed')

    def test_original_changed_during_save(self):
        self.publication_change('edit','captured')

    def test_require_absolute(self):
        spec=self.root/'relative.json'
        for directory in ('first','second'):
            cwd=self.project/directory
            cwd.mkdir()
            (cwd/'AGENTS.md').write_text(directory)
            for kind,name in [('edit','AGENTS.md'),('create','new.md')]:
                action=dict(self.edit(name,kind),source=name)
                spec.write_text(json.dumps(dict(actions=[action],comments=[])))
                result=self.cli('workflow','preview','--run',self.run,'--spec',spec,cwd=cwd,ok=False)
                self.assertIn('absolute',result.stderr)
                self.assertFalse((self.folder/'plan.json').exists())
        self.plan(self.edit('with spaces.md'),self.edit('new file.md','create'))

    def test_backup_single_read(self):
        source=self.pair('sample',assets=False)
        data=source/'data'
        recovery=self.project/'recovery'
        for size in (1,32):
            with data.open('wb') as stream:
                stream.truncate(size*1024*1024-(source/'SKILL.md').stat().st_size)
            action=dict(kind='skill_backup',source=str(source),recovery=str(recovery),
                        fingerprint=local_ops.bundle(source)['fingerprint'])
            with patch.object(local_ops,'bundle',wraps=local_ops.bundle) as scan, patch.object(journal,'bundle',scan):
                local_ops.check_operation(action,self.project)
                scan.assert_called_once_with(source)
            data.write_bytes(b'changed')
            with self.assertRaises(ValueError):
                local_ops.check_operation(action,self.project)
        action['fingerprint']=local_ops.bundle(source)['fingerprint']
        recovery.mkdir()
        with self.assertRaises(ValueError):
            local_ops.check_operation(action,self.project)
