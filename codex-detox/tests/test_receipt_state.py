"""Receipt accuracy and live backup eligibility."""
import subprocess
import unittest
from pathlib import Path

import test_full_review as fixtures


class StateTests(unittest.TestCase):
    base = fixtures.FullReview
    setUp, cli, read, rescan = base.setUp, base.cli, base.read, base.rescan
    pair, plan, step, edit = base.pair, base.plan, base.step, base.edit

    def assert_terminal(self, status):
        record = self.read('receipt.json')
        self.assertEqual(record['status'],status)
        self.assertNotIn('error',record)
        self.assertIsNone(record.get('pending'))
        summary = self.cli('detox','status','--run',self.run,'--summary').stdout
        self.assertIn('pending/error fields []',next(line for line in summary.splitlines() if line.startswith('receipt.json')))

    def test_preflight_failure_and_undo(self):
        first, second = self.edit(), self.edit('second.md')
        self.plan(first,second)
        self.step('reconcile',ok=False)
        Path(second['source']).write_text('External change')
        self.step(ok=False)
        record = self.read('receipt.json')
        self.assertEqual(record['preflight_failure'],dict(index=1,source=second['source']))
        self.assertFalse(record['preflight_complete'])
        self.assertEqual(record['skipped'],[0])
        self.assertIsNone(record['pending'])
        self.assertIn(second['source'],record['error'])
        self.assertEqual(Path(first['source']).read_text(),'Original reviewed rule.\n')
        self.assertEqual(Path(second['source']).read_text(),'External change')
        self.step('undo')
        self.assert_terminal('restored')

    def test_archive_recovery_summary(self):
        self.pair('fixture')
        self.rescan()
        selected = self.cli('detox','select','--run',self.run,'--item',1).stdout.strip()
        args = ['--run',self.run,'--selection',selected]
        token = self.cli('detox','preview',*args).stdout.split()[-1]
        args += ['--confirm',token]
        self.cli('detox','apply',*args,ok=False,
                 inject="""journal.safe_rename=fault(journal.safe_rename,before="raise OSError('transient')")""")
        self.assertIn('transient',self.read('receipt.json')['error'])
        self.cli('detox','apply',*args)
        self.assert_terminal('applied')

    def test_tracked_after_preview(self):
        source = self.pair('ordinary')
        def git(*args):
            subprocess.run(['git',*args],cwd=self.project,env=self.env,check=True,capture_output=True)
        git('init')
        self.plan(dict(kind='skill_backup',source=str(source),reason='fixture',
                       confirmed_scope=str(source.parent),dependency_reviewed=True,evidence=['fixture']))
        git('add','--',str(source.relative_to(self.project)))
        self.step(ok=False)
        self.assertIn('Git tracks',self.read('receipt.json')['error'])
        self.assertTrue(source.is_dir())
