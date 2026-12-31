"""Independent review regressions. Use disposable fixtures and no real provider calls."""
import json
import os
import subprocess
import sys
import unittest
from pathlib import Path
from unittest.mock import patch
from contextlib import contextmanager

import test_full_review as fixtures
import test_repocheck as reports
from core import digest, reject_overlaps
from inventory import bundle, finding
from routes import route_inventory
from local_ops import scope_file


class IndependentReview(unittest.TestCase):
    base = fixtures.FullReview
    setUp, cli, read, rescan = base.setUp, base.cli, base.read, base.rescan
    pair, plan, step = base.pair, base.plan, base.step
    annotate, observation = base.annotate, base.observation
    host = staticmethod(base.host)
    observe, records = reports.ReportRegression.observe, reports.ReportRegression.records

    def test_overlap_both_orders_and_shared_readers(self):
        self.pair('shared')
        self.rescan()
        key, action = next(iter(self.read('audit.json')['actions'].items()))
        archive = dict(kind='archive',id=key,reason='duplicate')
        backup = dict(kind='skill_backup',source=action['keep'],reason='backup',
                      confirmed_scope=str(Path(action['keep']).parent),dependency_reviewed=True,evidence=['fixture'])
        path = self.root/'mixed.json'
        for actions in ([archive,backup],[backup,archive]):
            path.write_text(json.dumps(dict(actions=actions,comments=[])))
            self.cli('workflow','preview','--run',self.run,'--spec',path,ok=False)
            self.assertFalse((self.folder/'plan.json').exists())
        sibling = dict(action,source=str(self.project/'other'))
        with self.assertRaises(ValueError):
            reject_overlaps([action,sibling])
        sibling['backup'] += '-other'
        reject_overlaps([action,sibling])
        for target in [Path(action['backup']),Path(action['backup']).parent,Path(action['backup'])/'file']:
            for pair in ([action,dict(source=str(target))],[dict(source=str(target)),action]):
                with self.assertRaises(ValueError):
                    reject_overlaps(pair)
        for target in [Path(action['keep']).parent,Path(action['keep'])/'file']:
            with self.assertRaises(ValueError):
                reject_overlaps([action, dict(source=str(target))])

    def test_keep_changed_during_move(self):
        source = self.pair('drift')
        self.rescan()
        key, action = next(iter(self.read('audit.json')['actions'].items()))
        self.plan(dict(kind='archive',id=key,reason='duplicate'))
        change = f"Path({action['keep']!r},'SKILL.md').write_text('changed')"
        self.step(ok=False,inject='local_ops.move=fault(local_ops.move,after='+repr(change)+')')
        record = self.read('receipt.json')
        self.assertEqual((record['status'],record['cursor']),('blocked',0))
        self.step('undo')
        self.assertTrue(source.exists())

    def test_protected_name_at_either_location(self):
        self.pair('codex-detox',body='---\nname: alias\n---\n')
        self.pair('alternative',body='---\nname: codex-detox\n---\n')
        ordinary = self.pair('ordinary')
        self.rescan()
        self.assertEqual([a['source'] for a in self.read('audit.json')['actions'].values()],[str(ordinary)])

    def test_git_case_alias(self):
        metadata = self.project/'.git'
        metadata.mkdir()
        (metadata/'config').touch()
        alias = self.project/'.GIT'
        if alias.exists():
            print('Case-insensitive Git alias tested')
        else:
            alias.mkdir()
            self.assertEqual(scope_file(alias/'ordinary',self.project),alias/'ordinary')
            alias = metadata
        for name in ['config','new']:
            with self.assertRaises(ValueError):
                scope_file(alias/name,self.project)
        self.assertEqual(scope_file(self.project/'file',self.project),self.project/'file')

    def test_event_failure_before_admission(self):
        self.plan(self.host())
        injection = """import observations
def refuse(*args, **kwargs):
    raise OSError('event write failure')
observations.save = refuse"""
        result = self.step(observed=self.observation(True),inject=injection,ok=False)
        self.assertIn('event write failure',result.stderr)
        self.assertNotIn('dispatch_granted',result.stdout)
        record = self.read('receipt.json')
        self.assertIsNone(record['pending'])
        self.assertEqual(record['steps'],[{}])
        self.assertTrue(json.loads(self.step(observed=self.observation(True)).stdout)['dispatch_granted'])
        self.step(observed=self.observation(True),ok=False)
        self.step('reconcile',observed=self.observation(False))

    def test_refused_host_undo_preserves_completion(self):
        self.plan(self.host())
        self.step(observed=self.observation(True))
        self.step('reconcile',observed=self.observation(False))
        prior = self.read('receipt.json')
        self.step('undo',ok=False)
        self.step()
        self.assertEqual(self.read('receipt.json'),prior)
        self.rescan()
        self.plan(self.host())
        self.step(observed=self.observation(True))

    def test_report_interrupted_after_real_replacements(self):
        self.observe('initial')
        for name, interruption in [('findings.json','raise KeyboardInterrupt'),('observations.json','os._exit(76)')]:
            before = self.records()
            code = """import review
from pathlib import Path
original = review.exclusive_move
def interrupt(self, target):
    result = original(self,target)
    if target.name == NAME and target.parent.name == RUN:
        review.exclusive_move = original
        STOP
    return result
review.exclusive_move = interrupt""".replace('NAME',repr(name)).replace('RUN',repr(self.run)).replace('STOP',interruption)
            failure = self.observe(name,ok=False,inject=code)
            if name=='observations.json':
                self.assertEqual(failure.returncode,76)
            else:
                self.assertIn('KeyboardInterrupt',failure.stderr)
            self.cli('detox','status','--run',self.run)
            self.assertEqual(self.records(),before)
            self.observe(name)
            self.assertEqual(sum(r['id']==name for r in self.read('observations.json')),1)

    def test_legacy_selection_revision(self):
        source = self.pair('revision')
        self.rescan()
        selected = self.cli('detox','select','--run',self.run,'--item',1).stdout.strip()
        args = ['--run',self.run,'--selection',selected]
        first = self.cli('detox','preview',*args).stdout.split()[-1]
        self.annotate()
        self.cli('detox','apply',*args,'--confirm',first,ok=False)
        self.assertTrue(source.exists())
        self.assertFalse((self.folder/'receipt.json').exists())
        self.rescan()
        selected = self.cli('detox','select','--run',self.run,'--item',1).stdout.strip()
        args = ['--run',self.run,'--selection',selected]
        token = self.cli('detox','preview',*args).stdout.split()[-1]
        self.cli('detox','apply',*args,'--confirm',token)
        self.cli('detox','undo','--run',self.run,'--confirm',token)
        self.assertTrue(source.exists())

    def test_archive_receipt_capacity(self):
        source = self.pair('capacity')
        self.rescan()
        path = self.root/'notes.json'
        path.write_text(json.dumps([dict(area='Skills',title=str(i),detail='fixture') for i in range(510)]))
        self.cli('detox','annotate','--notes',path,'--run',self.run)
        report = self.read('findings.json')
        key = next(iter(self.read('audit.json')['actions']))
        notes = [dict(id=r['id'],text='') for r in report['items'][-510:]]
        payload = dict(format='codex-detox-review-v2',run=self.run,findings_revision=report['revision'],
                       purpose='review-selection',approval=None,items=[dict(id=key,action='Archive project copy')],comments=notes)
        def encode():
            return json.dumps(payload,separators=(',',':'))
        each = (1048500-len(encode()))//len(notes)
        self.assertLessEqual(each,2000)
        args = ['--run',self.run,'--selection',path]
        for note in notes:
            note['text']='x'*each
        path.write_text(encode())
        self.assertLess(path.stat().st_size,1048576)
        refused = self.cli('detox','preview',*args,ok=False)
        self.assertNotIn('Confirmation:',refused.stdout)
        self.assertTrue(source.exists())
        for note in notes:
            note['text']='x'*1800
        path.write_text(encode())
        token = self.cli('detox','preview',*args).stdout.split()[-1]
        self.cli('detox','apply',*args,'--confirm',token)
        self.cli('detox','undo','--run',self.run,'--confirm',token)
        self.assertTrue(source.exists())

    def test_schedule_preflight_and_roundtrip(self):
        path = self.root/'schedule.json'
        def call(command, value, token=None, ok=True):
            path.write_text(json.dumps(value))
            args = [] if token is None else ['--confirm',token]
            return self.cli('schedules',command,'--run',self.run,'--observed',path,*args,ok=ok)
        value = dict(id='big',title='x'*(1048576-450),enabled=True)
        token = digest(dict(run=self.run,id=value['id'],title=value['title'],before=True,after=False))
        result = call('prepare',value,token,ok=False)
        self.assertNotIn('Dispatch admission',result.stderr)
        self.assertFalse(list((self.home/'.codex/detox-locks').glob('*/active.json')))
        self.assertFalse(list(self.folder.glob('schedule-*.json')))
        call('preview',value,ok=False)
        value = dict(id='small',title='Fixture',enabled=True)
        token = call('preview',value).stdout.split()[-1]
        for op, enabled in [('prepare',True),('verify',False),('prepare-undo',False),('verify-undo',True)]:
            call(op,dict(value,enabled=enabled),token)

    def test_only_typed_metadata(self):
        before = self.records()
        path = self.root/'note.json'
        note = dict(area='Skills',title='fixture',source='fixture',observed_at='today',window='day',
                    coverage='fixture',id='test',origin='export')
        for metadata in [dict(status={'body':'sentinel'}),dict(permissions=[{'commands':['sentinel']}]),
                         dict(run_counts={'body':1}),dict(loaded=1)]:
            path.write_text(json.dumps([dict(note,metadata=metadata)]))
            self.cli('detox','observe','--run',self.run,'--notes',path,ok=False)
            self.assertEqual(before,self.records())
        path.write_text(json.dumps([dict(note,metadata=dict(run_counts={'total':4,'failed':1},permissions=['read']))]))
        self.cli('detox','observe','--run',self.run,'--notes',path)

    @unittest.skipUnless(hasattr(os,'mkfifo'),'POSIX FIFO only')
    def test_fifo_does_not_block(self):
        self.pair('normal')
        folder = self.project/'.agents/skills/pipe'
        folder.mkdir()
        os.mkfifo(folder/'SKILL.md')
        result = subprocess.run([sys.executable,'-B',str(fixtures.fixture.SCRIPTS/'detox.py'),
                                 'scan','--project',str(self.project)],env=self.env,timeout=5,
                                check=True,capture_output=True,text=True)
        rows = json.loads((Path(result.stdout.strip()).parent/'findings.json').read_bytes())['items']
        self.assertTrue(any(r['title']=='Manual review' and r['source']==str(folder) for r in rows))
        self.assertTrue(any(r['title']=='normal' for r in rows))

    def test_bounded_enumeration(self):
        from types import SimpleNamespace
        folder = self.pair('bounded')
        original = bundle(folder)['fingerprint']
        for n in (10000,20000):
            visited = []
            @contextmanager
            def children(path):
                def items():
                    for i in range(n):
                        visited.append(i)
                        yield SimpleNamespace(name=str(i))
                yield items()
            with patch('inventory.os.scandir',children), self.assertRaisesRegex(ValueError,'4096 entries'):
                bundle(folder)
            self.assertLessEqual(len(visited),4097)
            self.assertGreater(len(visited),0)
        self.assertEqual(original,bundle(folder)['fingerprint'])

    def test_reference_map_occurrences(self):
        import routes
        (self.project/'AGENTS.md').write_text('Read docs/FILES.md.')
        (self.project/'docs').mkdir()
        guide = self.project/'docs/FILES.md'
        (self.project/'a.md').write_text('Plan')
        for line, count in [('Read a.md and [link](a.md)',1),
                            ('Read [link](a.md) and a.md',1),('Read [link](a.md)',0)]:
            guide.write_text(line)
            rows = {row['title']:row['detail'] for row in route_inventory(self.project,finding)}
            self.assertEqual(rows['Instruction reading cost'].count('a.md — 4 bytes'),count)
            self.assertIn('Partial instruction coverage',rows)
        for count in (64,128):
            guide.write_text('Read a.md.\n'*count)
            with patch('routes.clause_refs',wraps=routes.clause_refs) as calls:
                rows = route_inventory(self.project,finding)
            self.assertIn('a.md — 4 bytes',str(rows))
            self.assertLessEqual(calls.call_count,count+2)

    def test_unicode_comments(self):
        report = self.read('findings.json')
        key = report['items'][0]['id']
        path = self.root/'comments.json'
        for text, valid in [('🚀'*1001,True),('🚀'*2000,True),('🚀'*2001,False),('\u0085',False),('\ud800',False),('\udfff',False)]:
            value = dict(format='codex-detox-review-v2',run=self.run,findings_revision=report['revision'],
                         purpose='review-selection',approval=None,items=[],comments=[dict(id=key,text=text)])
            path.write_text(json.dumps(value))
            out = self.cli('detox','preview','--run',self.run,'--selection',path,ok=valid)
            if text in (chr(0xd800),chr(0xdfff)):
                self.assertIn('Invalid Unicode in review comment',out.stderr)
            if valid:
                self.assertEqual(json.loads(out.stdout.split('Confirmation:')[0])['all_comments'][0]['text'],text)

    def test_never_admitted_schedule_does_not_block_new_run(self):
        from observations import observation_record
        plan = dict(run=self.run,id='abandoned',title='fixture',before=True,after=False)
        receipt = self.folder/('schedule-'+digest(plan['id'])+'.json')
        record = observation_record(plan=plan,status='new',confirmation=digest(plan))
        receipt.write_text(json.dumps(record))
        directory = self.home/'.codex/detox-locks'/digest(os.path.normcase(os.path.abspath(self.project)))
        directory.mkdir(parents=True)
        (directory/'active.json').write_text(json.dumps(dict(receipt=str(receipt))))
        self.rescan()
        self.plan(self.host())
        self.step(observed=self.observation(True))
        self.assertEqual(json.loads(receipt.read_text()),record)

    def test_legacy_receipt_uses_original_confirmation(self):
        source = self.pair('old')
        self.rescan()
        key, action = next(iter(self.read('audit.json')['actions'].items()))
        token = digest([self.run,[key],[action]])
        record = dict(ids=[key],plan=[action],confirmation=token,status='applying',
                      completed=[],restored=[],direction='apply')
        (self.folder/'receipt.json').write_text(json.dumps(record))
        selection = self.root/'old.json'
        selection.write_text(json.dumps(dict(run=self.run,ids=[key])))
        (self.folder/'findings.json').unlink()
        self.cli('detox','apply','--run',self.run,'--selection',selection,'--confirm',token)
        self.assertFalse(source.exists())
        self.cli('detox','undo','--run',self.run,'--confirm',token)
        self.assertTrue(source.exists())
