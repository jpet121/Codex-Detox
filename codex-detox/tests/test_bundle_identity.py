"""Verify bundle identity after durable move intent and before rename."""
import json
from pathlib import Path
import unittest

import test_full_review as fixtures
from inventory import bundle


class SkillMoves(unittest.TestCase):
    base=fixtures.FullReview
    setUp,cli,read,rescan=base.setUp,base.cli,base.read,base.rescan
    pair,plan,step=base.pair,base.plan,base.step

    def test_embedded_metadata(self):
        for kind in ('file','directory'):
            skill=self.pair(kind)
            alias=skill/'.GIT'
            if kind=='file':
                alias.write_text('gitdir: elsewhere')
            else:
                alias.mkdir()
            metadata=skill/'.git'
            same = metadata.exists() and metadata.samefile(alias)
            print('Embedded .GIT',kind,'aliases .git:',same)
            if same:
                with self.assertRaisesRegex(ValueError,'embedded bundle'):
                    bundle(skill)
                spec=self.root/'spec.json'
                spec.write_text(json.dumps(dict(actions=[self.backup(skill)],comments=[])))
                self.cli('workflow','preview','--run',self.run,'--spec',spec,ok=False)
                self.assertFalse((self.folder/'plan.json').exists())
                self.assertTrue(alias.exists())
            else:
                self.assertEqual(bundle(skill)['name'],kind)

    def backup(self,source):
        return dict(kind='skill_backup',source=str(source),reason='fixture',
                    confirmed_scope=str(source.parent),dependency_reviewed=True,evidence=['fixture'])

    def exercise(self,mode):
        source=self.pair('sample')
        self.rescan()
        key,archive=next(iter(self.read('audit.json')['actions'].items()))
        if mode=='standalone':
            spec=self.root/'selection.json'
            spec.write_text(json.dumps(dict(run=self.run,ids=[key])))
            args=['--run',self.run,'--selection',spec]
            token=self.cli('detox','preview',*args).stdout.split()[-1]
            def command(undo,**kw):
                opts=['--run',self.run] if undo else args
                return self.cli('detox','undo' if undo else 'apply',*opts,'--confirm',token,**kw)
            module,rename='journal','safe_rename'
        else:
            self.plan(self.backup(source) if mode=='backup' else dict(kind='archive',id=key,reason='fixture'))
            def command(undo,**kw):
                return self.step('undo' if undo else 'next',**kw)
            module,rename='local_ops','move'
        backup=Path(archive['backup'] if mode!='backup' else self.read('plan.json')['actions'][0]['recovery'])
        for undo in (False,True):
            start,end=(backup,source) if undo else (source,backup)
            helper=start/'assets/sample.bin'
            old=helper.read_bytes()
            trigger="value.get('pending') is True" if mode=='standalone' else (
                "value['steps'][0].get('phase')=="+repr('undo-moving' if undo else 'moving'))
            hook=f"""from pathlib import Path
save={module}.save
def change(path,value,**kw):
    save(path,value,**kw)
    if {trigger}:
        Path({str(helper)!r}).write_bytes(b'changed')
def refuse(*args):
    raise AssertionError('unexpected rename')
{module}.save=change
{module}.{rename}=refuse"""
            result=command(undo,inject=hook,ok=False)
            self.assertNotIn('unexpected rename',result.stderr)
            self.assertEqual(self.read('receipt.json')['status'],'blocked')
            self.assertEqual(helper.read_bytes(),b'changed')
            self.assertFalse(end.exists())
            helper.write_bytes(old)
            command(undo)
            self.assertTrue(end.is_dir())

    def test_standalone(self):
        self.exercise('standalone')

    def test_mixed(self):
        self.exercise('mixed')

    def test_backup(self):
        self.exercise('backup')
