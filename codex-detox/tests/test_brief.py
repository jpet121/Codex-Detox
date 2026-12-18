"""Read-only summaries never substitute for original evidence."""
from contextlib import redirect_stdout
from io import StringIO
import json
from pathlib import Path
import sys
import tempfile
import unittest
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1]/'scripts'))
from brief import findings
from core import digest, save
from detox import status
from inventory import finding


class Brief(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.folder = Path(tmp.name).resolve()
        save(self.folder/'run.json', dict(project=str(self.folder)))
        self.rows = [finding('Memory', 'Conditional reading paths',
                             f'path via file:1 ~{n} tokens including ancestors.', self.folder/str(n))
                     for n in (123, 100)]
        self.revision = digest(self.rows)
        self.path = self.folder/'findings.json'
        save(self.path, dict(items=self.rows, revision=self.revision))

    def read(self, **kwargs):
        output = StringIO()
        with patch('brief.run_path', return_value=self.folder), redirect_stdout(output):
            findings('run', **kwargs)
        return output.getvalue()

    def test_expand_and_preserve(self):
        before = self.path.read_bytes()
        self.assertIn('Same paths as #1', self.read())
        self.assertIn('100', self.read())
        index = self.read(index=True)
        self.assertNotIn('file:1', index)
        for row in self.rows:
            prefix = row['id'][:8]
            self.assertIn(prefix, index)
            self.assertEqual(json.loads(self.read(id=prefix, revision=self.revision)), row)
        self.assertEqual(before, self.path.read_bytes())

    def test_fail_closed(self):
        key = self.rows[0]['id']
        for options in [dict(id=key), dict(id=key, revision='old'),
                        dict(id='unknown-id', revision=self.revision)]:
            with self.assertRaises(ValueError):
                self.read(**options)
        self.rows[1]['id'] = key[:8]+'a'*56
        revision = digest(self.rows)
        save(self.path, dict(items=self.rows, revision=revision))
        with self.assertRaises(ValueError):
            self.read(id=key[:8], revision=revision)
        save(self.path, dict(items=self.rows, revision=self.revision))
        with self.assertRaises(ValueError):
            self.read()

    def test_different_routes_remain_visible(self):
        self.rows[1]['detail'] += ' Additional prerequisite.'
        save(self.path, dict(items=self.rows, revision=digest(self.rows)))
        self.assertIn('Additional prerequisite.', self.read())
        self.assertNotIn('Same paths', self.read())

    def test_summary_checks_current_paths_and_keeps_full_status(self):
        save(self.folder/'receipt.json', dict(ids=['a'], status='blocked', error='fixture-error'))
        save(self.folder/'audit.json', dict(actions={'a': {}}))
        with patch('detox.run_path', return_value=self.folder), patch(
                'detox.observed', return_value={'source': 'changed'}) as observe:
            for summary in [True, False]:
                output = StringIO()
                with redirect_stdout(output):
                    status('run', summary)
                self.assertIn('changed', output.getvalue())
                self.assertIn('blocked', output.getvalue())
                self.assertEqual('fixture-error' in output.getvalue(), not summary)
            self.assertEqual(observe.call_count, 2)
