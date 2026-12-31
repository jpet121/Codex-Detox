"""Boundary contracts for scanner work, evidence and coverage."""
import errno
import json
import os
import sys
import unittest
import test_workflow as fixture

sys.path.insert(0, str(fixture.SCRIPTS))
from inventory import instruction_lines, link_arguments
from routes import directives, route_inventory
from inventory import finding


class Scans(unittest.TestCase):
    setUp = fixture.WorkflowTests.setUp
    cli = fixture.WorkflowTests.cli
    rescan = fixture.WorkflowTests.rescan

    def test_malformed_suffix(self):
        class Counted(str):
            visits = 0

            def __getitem__(self, index):
                self.visits += 1
                return super().__getitem__(index)

        for size in (8192, 16384, 32768):
            text = Counted('[ok](missing.md)' + '](' * size)
            self.assertEqual(list(link_arguments(text)), [('missing.md', 'missing.md')])
            self.assertLessEqual(text.visits, 2 * len(text))
            rows = instruction_lines(self.project/'AGENTS.md', text, {})
            self.assertEqual(len(rows), 2)
            self.assertEqual(rows[1]['title'], 'Incomplete link coverage')
            self.assertTrue(rows[0]['detail'].endswith(' → missing.md'))

    def test_incomplete_and_angle_destinations(self):
        path = self.project/'AGENTS.md'
        rows = instruction_lines(path,'[broken](unfinished [ok](missing.md)',{})
        self.assertEqual([r['title'] for r in rows],['Incomplete link coverage'])
        for name in ('a)b.md','a(b.md'):
            (self.project/name).write_text('ok')
            self.assertEqual(instruction_lines(path,f'[ok](<{name}> "Title")',{}),[])

    def test_neighbor_boundaries(self):
        for size in (8192,16384,32768):
            warnings=[]
            self.assertEqual(list(link_arguments("[one](<"+"a"*size, warnings)),[])
            self.assertEqual(len(warnings),1)
        file = self.project/'AGENTS.md'
        for first in ('<oops)', 'unfinished', '<oops', 'file.md "unfinished'):
            for second in ('<missing.md>', '<../private.md>', '../private.md'):
                text = f'[bad]({first} [ok]({second})'
                rows = instruction_lines(file,text,{})
                self.assertNotIn('private.md',str(rows))
                self.assertTrue(any(row['title'] in ('Incomplete link coverage',
                    'Excluded route target','Missing route target') for row in rows))
                for row in rows:
                    if row['title']=='Missing route target':
                        self.assertNotIn('[ok]',row['detail'])
        rows = instruction_lines(file,'[one](<a)b.md>) [two](<../private.md>)',{})
        self.assertEqual([r['title'] for r in rows],['Missing route target','Excluded route target'])
        self.assertNotIn('private.md',str(rows))

    def test_titles(self):
        file = self.project/'AGENTS.md'
        for name in ('guide.md', 'guide two.md'):
            (self.project/name).write_text('x')
        text = """Read [Guide](guide.md "Setup").
Read [More](<guide two.md> 'Details').
Read [Gone](<gone file.md> "See (here)").
Read [Gone](missing.md (title)).
Read [External](../outside.md "private")."""
        rows = instruction_lines(file, text, {})
        self.assertEqual([row['detail'] for row in rows], [
            f'{file}:3 → <gone file.md> "See (here)"',
            f'{file}:4 → missing.md (title)',
            f'{file}:5 → 1 distinct target excluded'])
        self.assertEqual(list(directives(text))[:2], [(1, 'guide.md'), (2, 'guide two.md')])

    def test_long_lines(self):
        (self.project/'guide.md').write_bytes(b'xxxxxxx\n'*1024)
        for size in (2048, 2049, 32000):
            text = 'Read guide.md. '.ljust(size,'x')
            self.assertEqual(list(directives(text)), [(1,'guide.md')])
            (self.project/'AGENTS.md').write_text(text)
            rows = route_inventory(self.project, finding)
            self.assertEqual(any('long instruction line' in r['detail'] for r in rows), size > 2048)
            self.assertFalse(list(directives('~~~\n'+text+'\n~~~')))

    @unittest.skipUnless(os.name == 'posix', 'POSIX byte filenames')
    def test_byte_path(self):
        for parent in (self.project, self.project/'.agents/skills'):
            path = parent/os.fsdecode(b'bad\xff')
            try:
                path.mkdir(parents=True)
            except OSError as exc:
                if exc.errno == errno.EILSEQ:
                    self.skipTest('Filesystem rejects non-UTF-8 filenames')
                raise
            (path/'SKILL.md').write_text('x')
        (self.project/'AGENTS.md').write_text('[missing](gone.md)')
        folder = self.rescan()
        (folder/'report.html').read_text(encoding='utf-8')
        rows = json.loads((folder/'findings.json').read_text(encoding='utf-8'))['items']
        self.assertTrue(any('non-UTF-8 path' in row['detail'] for row in rows))
        self.assertIn('Missing route target', [row['title'] for row in rows])
