"""Exercise report publication and duplicate skill comparisons through the CLI."""
import json
import unittest
import test_workflow


class ReportRegression(unittest.TestCase):
    setUp = test_workflow.WorkflowTests.setUp
    cli = test_workflow.WorkflowTests.cli
    rescan = test_workflow.WorkflowTests.rescan

    def observe(self, identifier, project='project', **options):
        note = dict(area='Interface', id=identifier, title='Fixture', origin='export',
                    source='sample', observed_at='2026-01-01T00:00:00Z', window='one day',
                    coverage='fixture', metadata={} if project is None else {'project': project})
        path = self.root/'note.json'
        path.write_text(json.dumps([note]), encoding='utf-8')
        return self.cli('detox', 'observe', '--run', self.run, '--notes', path, **options)

    def records(self):
        return {name: (self.folder/name).read_bytes()
                for name in ['observations.json', 'findings.json', 'report.html']}

    def test_observation_bound(self):
        self.observe('a'*600000)
        before = self.records()
        result = self.observe('b'*600000, ok=False)
        self.assertIn('Record exceeds', result.stderr)
        for name, data in self.records().items():
            self.assertTrue(data == before[name], name)
        self.observe('small')
        self.assertEqual(len(json.loads(self.records()['observations.json'])), 2)

    def test_publication_rollback(self):
        before = self.records()
        inject = """import review
from pathlib import Path
original = review.exclusive_move
def fail_once(self, target):
    if Path(target).name == 'report.html':
        review.exclusive_move = original
        raise OSError('fixture publication failure')
    return original(self, target)
review.exclusive_move = fail_once"""
        result = self.observe('one', inject=inject, ok=False)
        self.assertIn('fixture publication failure', result.stderr)
        self.assertEqual(self.records(), before)
        self.observe('one')

    def test_project_label(self):
        before = self.records()
        self.observe('one', 42, ok=False)
        self.assertEqual(self.records(), before)
        self.observe('one', '42')
        self.observe('two', '')
        self.observe('three', None)
        rows = json.loads(self.records()['findings.json'])['items']
        self.assertEqual([r['folder'] for r in rows[-3:]], ['42', 'Personal setup', 'Personal setup'])

    def skill(self, name):
        folder = self.project/'.agents/skills'/name
        folder.mkdir(parents=True)
        (folder/'SKILL.md').write_text('---\nname: repeated\n---\nFixture\n')
        return folder

    def skills(self):
        path = self.rescan()/'findings.json'
        rows = json.loads(path.read_bytes())['items']
        return {r['source']: r['detail'] for r in rows if r['title'] == 'repeated'}

    def test_duplicate_growth(self):
        sources = set()
        sizes = []
        for end in (100, 200):
            for i in range(len(sources), end):
                sources.add(str(self.skill(f'copy-{i:03}')))
            rows = self.skills()
            self.assertEqual(set(rows), sources)
            sizes.append((self.folder/'findings.json').stat().st_size)
        print('Findings bytes for 100 and 200 copies:', *sizes)
        self.assertLessEqual(sizes[1], 2.2*sizes[0])
        self.assertIn('200 identical', next(iter(rows.values())))
        changed = self.skill('variant')
        (changed/'extra.txt').touch()
        self.assertIn('extra.txt', self.skills()[str(changed)])

    def test_peer_labels(self):
        a, b, c = [self.skill(n) for n in 'abc']
        for i in range(41):
            (b/f'diff-{i:02}').touch()
        (c/'other').touch()
        rows = self.skills()
        lines = rows[str(a)].splitlines()
        self.assertTrue(any(str(b) in line and '1 omitted' in line and
                            'diff-39' in line and 'diff-40' not in line for line in lines))
        self.assertTrue(any(str(c) in line and 'other' in line for line in lines))

        for source in (a, b, c):
            for peer in (a, b, c):
                if peer != source:
                    self.assertIn(f'Bundle differences versus {peer}:', rows[str(source)])
        for source, peer in [(b, c), (c, b)]:
            self.assertTrue(any(str(peer) in line and '2 omitted' in line
                                for line in rows[str(source)].splitlines()))

    def test_cleanup_warning(self):
        inject = '''import shutil
def refuse_cleanup(*args, **kwargs):
    raise OSError('fixture cleanup failure')
shutil.rmtree = refuse_cleanup'''
        result = self.observe('committed', inject=inject)
        stage, = self.folder.glob('.publish-*')
        self.assertIn(str(stage), result.stderr)
        self.assertIn('fixture cleanup failure', result.stderr)
        before = self.records()
        self.assertEqual(json.loads(before['observations.json'])[0]['id'], 'committed')
        row = json.loads(before['findings.json'])['items'][-1]
        self.assertIn(row['id'].encode(), before['report.html'])
        fail = inject + '''
import review
from pathlib import Path
replace = review.exclusive_move
def fail_report(self, target):
    if self.name == 'report.html' and Path(target).name == 'report.html':
        raise OSError('fixture report failure')
    return replace(self, target)
review.exclusive_move = fail_report'''
        result = self.observe('retry', inject=fail, ok=False)
        self.assertIn('fixture report failure', result.stderr)
        self.assertIn('fixture cleanup failure', result.stderr)
        self.assertEqual(self.records(), before)
        self.observe('retry')
        self.assertEqual(len(json.loads(self.records()['observations.json'])), 2)

    def test_scan_visibility(self):
        state = self.folder.parent
        latest = (state/'latest.json').read_bytes()
        args = ('detox','scan','--project',self.project)
        for _ in range(2):
            failure = self.cli(*args, ok=False, inject="""
original = detox.render
def oversized(folder, rows):
    rows[0]['detail'] = 'x' * 1048576
    original(folder, rows)
detox.render = oversized""")
            self.assertIn('Record exceeds',failure.stderr)
            self.assertEqual(set(state.iterdir()),{state/'latest.json',self.folder})
        failure = self.cli(*args, ok=False, inject="""
detox.save = fault(detox.save,after="if path.name=='audit.json': os._exit(76)")""")
        self.assertEqual(failure.returncode,76)
        stage, = state.glob('.scan-*')
        self.assertEqual((state/'latest.json').read_bytes(),latest)
        self.cli('detox','status','--run',self.run)
        self.cli('detox','status','--run',stage.name[6:],ok=False)
        retry = self.cli(*args)
        self.assertIn(str(stage),retry.stderr)
        self.assertNotEqual((state/'latest.json').read_bytes(),latest)

    def check_conflict(self, direction):
        original = self.records()['findings.json']
        result = self.observe('one', ok=False, inject=f"""
import review
move = review.exclusive_move
def intervene(src,dst):
    if '{direction}' == 'withdrawn' and dst.name == 'report.html':
        raise OSError('start rollback')
    if dst.name == '{direction}-findings.json':
        src.write_bytes(b'intervening edit')
    return move(src,dst)
review.exclusive_move = intervene""")
        self.assertIn('Conflicting report edit',result.stderr)
        stage, = self.folder.glob('.publish-*')
        for _ in range(2):
            self.assertEqual((stage/(direction+'-findings.json')).read_bytes(),b'intervening edit')
            self.assertEqual((stage/'old-findings.json').read_bytes(),original)
            self.assertTrue((self.folder/'.publication.json').exists())
            self.cli('detox','status','--run',self.run,ok=False)

    def test_forward_conflict(self):
        self.check_conflict('live')

    def test_rollback_conflict(self):
        self.check_conflict('withdrawn')

    def test_exit_in_publication_gap(self):
        for direction in ('live','withdrawn'):
            before = self.records()
            failure = self.observe('one',ok=False,inject=f"""
import review
move = review.exclusive_move
def interrupt(src,dst):
    if '{direction}' == 'withdrawn' and dst.name == 'report.html':
        raise OSError('start rollback')
    move(src,dst)
    if dst.name == '{direction}-findings.json':
        os._exit(76)
review.exclusive_move = interrupt""")
            self.assertEqual(failure.returncode,76)
            self.cli('detox','status','--run',self.run)
            self.assertEqual(self.records(),before)
            self.assertFalse(list(self.folder.glob('.publish-*')))

    def test_new_occupant_after_capture(self):
        original = self.records()['findings.json']
        self.observe('one',ok=False,inject="""
import review
move = review.exclusive_move
def occupy(src,dst):
    move(src,dst)
    if dst.name == 'live-findings.json':
        src.write_bytes(b'new occupant')
review.exclusive_move = occupy""")
        self.cli('detox','status','--run',self.run,ok=False)
        stage, = self.folder.glob('.publish-*')
        self.assertEqual((self.folder/'findings.json').read_bytes(),b'new occupant')
        self.assertEqual((stage/'live-findings.json').read_bytes(),original)
        self.assertNotEqual((stage/'findings.json').read_bytes(),original)
