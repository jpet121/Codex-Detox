"""One home may coordinate several nested project roots."""
import unittest
from pathlib import Path
import tempfile
from unittest.mock import patch
import test_full_review as fixtures
import core


class NestedReservations(unittest.TestCase):
    base=fixtures.FullReview
    setUp,cli,step,plan=base.setUp,base.cli,base.step,base.plan
    pair,rescan,edit=base.pair,base.rescan,base.edit

    def test_nested_skill(self):
        outer=self.project
        self.project=outer/'sub'
        self.project.mkdir()
        skill=self.pair('nested')
        self.project=outer
        self.plan(self.edit('sub/.agents/skills/nested/notes.md'), self.edit('second','create'))
        self.step()
        first=self.folder,self.run,self.token
        self.project=outer/'sub'
        backup=dict(kind='skill_backup',source=str(skill),reason='fixture',
                    confirmed_scope=str(skill.parent),dependency_reviewed=True,evidence=['reviewed'])
        self.rescan()
        self.plan(backup)
        self.assertIn('Overlapping unfinished',self.step(ok=False).stderr)
        self.assertTrue((skill/'notes.md').exists())
        self.folder,self.run,self.token=first
        self.step()
        self.rescan()
        self.plan(backup)
        self.step()
        self.assertFalse(skill.exists())
        self.step('undo')
        self.assertTrue(skill.exists())

    def test_siblings_and_ancestor(self):
        with tempfile.TemporaryDirectory() as tmp,patch.object(core,'CONFIG',Path(tmp).resolve()):
            root=core.CONFIG
            first=root/'one'
            second=root/'two'
            core.save(first,dict(status='ready'))
            core.save(second,dict(status='ready'))
            with core.mutation_scope(first,[root/'a',root/'shared']) as reserve:
                reserve()
                with core.mutation_scope(second,[root/'b',root/'sibling']) as another:
                    another()
            with self.assertRaisesRegex(ValueError,'Overlapping unfinished'):
                with core.mutation_scope(second,[root/'b',root/'shared'/'item']):
                    self.fail()

    def test_legacy_pointer(self):
        with tempfile.TemporaryDirectory() as tmp,patch.object(core,'CONFIG',Path(tmp).resolve()):
            root=core.CONFIG
            owner=root/'prior'/'receipt.json'
            target=root/'skills'/'legacy'/'notes.md'
            actions=[dict(kind='edit',source=str(target))]
            core.save(owner,dict(status='ready'))
            core.save(owner.parent/'plan.json',dict(actions=actions))
            key=core.digest(core.os.path.normcase(str(target)))
            core.save(root/'detox-locks'/key/'active.json',dict(receipt=str(owner)))
            with self.assertRaisesRegex(ValueError,'Overlapping unfinished'):
                with core.mutation_scope(root/'new',[root/'sub',target.parent]):
                    self.fail()
            core.save(owner,dict(status='complete'))
            with core.mutation_scope(root/'new',[root/'sub',target.parent]):
                pass
