"""Exercise the full-review cases on disposable projects and provider-shaped fixtures."""
import json
import subprocess
import sys
import time
import unittest
from datetime import datetime, timedelta, timezone
from pathlib import Path
from unittest.mock import patch

import test_workflow as fixture

sys.path.insert(0, str(fixture.SCRIPTS))
import routes
from inventory import finding


class FullReview(unittest.TestCase):
    setUp = fixture.WorkflowTests.setUp
    cli = fixture.WorkflowTests.cli
    plan = fixture.WorkflowTests.plan
    step = fixture.WorkflowTests.step
    edit = fixture.WorkflowTests.edit
    host = staticmethod(fixture.WorkflowTests.host)
    observation = fixture.WorkflowTests.observation
    rescan = fixture.WorkflowTests.rescan
    pair = fixture.WorkflowTests.pair

    def read(self, name):
        return json.loads((self.folder/name).read_bytes())

    def next_args(self):
        return ['--run', self.run, '--confirm', self.token]

    def test_rejected_first_command_does_not_reserve(self):
        self.plan(self.edit())
        self.cli('workflow', 'next', *self.next_args(), ok=False)
        self.assertFalse((self.folder/'receipt.json').exists())
        self.assertFalse(list((self.home/'.codex/detox-locks').glob('*/active.json')))
        self.rescan()
        self.plan(self.edit())
        self.step()

    def test_interrupted_reservation_has_receipt(self):
        self.plan(self.edit())
        inject = """import core
save = core.save
def stop(path, value, **kwargs):
    save(path, value, **kwargs)
    if path.name == 'active.json':
        os._exit(75)
core.save = stop"""
        self.assertEqual(self.step(ok=False, inject=inject).returncode, 75)
        self.assertTrue((self.folder/'receipt.json').is_file(), 'Reservation without a receipt')
        self.assertEqual(self.read('receipt.json')['status'], 'ready')
        self.step()
        self.step('undo')

    def annotate(self):
        path = self.root/'notes.json'
        path.write_text(json.dumps([dict(area='Skills', title='Extra', detail='Review again')]))
        self.cli('detox','annotate','--notes',path,'--run',self.run)

    def test_review_drift_and_started_recovery(self):
        self.plan(self.edit('new.md','create'))
        self.annotate()
        self.step(ok=False)
        self.assertFalse((self.project/'new.md').exists())
        self.assertFalse((self.folder/'receipt.json').exists())
        self.rescan()
        self.plan(self.edit('new.md','create'))
        self.step()
        self.annotate()
        self.step('undo')
        self.assertFalse((self.project/'new.md').exists())

    def test_no_effect_host_patch(self):
        path = self.root/'host.json'
        action = self.host()
        action['after'] = {'enabled': True}
        path.write_text(json.dumps(dict(actions=[action,self.edit('later.md','create')], comments=[])))
        self.cli('workflow','preview','--spec',path,'--run',self.run,ok=False)
        self.assertFalse((self.folder/'plan.json').exists())

    def test_reconciliation_order(self):
        self.plan(self.host(),self.edit('later.md','create'))
        self.step(observed=self.observation(True))
        stale = (datetime.now(timezone.utc)-timedelta(minutes=2)).isoformat()
        self.step('reconcile', observed=self.observation(False, observed_at=stale),ok=False)
        self.assertEqual(self.read('receipt.json')['cursor'],0)
        self.assertFalse((self.project/'later.md').exists())
        self.step('reconcile',observed=self.observation(True))
        old = self.read('receipt.json')['steps'][0]['last_read']
        self.step('reconcile',observed=self.observation(False,observed_at=old),ok=False)
        self.step('reconcile',observed=self.observation(False))
        self.step()
        self.assertTrue((self.project/'later.md').exists())

    def test_decision_reference_limits(self):
        self.plan(self.edit())
        args = self.next_args()
        for command in ('next','undo'):
            self.cli('workflow',command,*args,'--approval-ref','x'*2001,ok=False)
            self.cli('workflow',command,*args,'--approval-ref','x'*2000)
        self.rescan()
        self.plan(self.host())
        self.step(observed=self.observation(True))
        before = self.read('receipt.json')
        self.step('reconcile',observed=self.observation(True),retry='r'*2001,ok=False)
        self.assertEqual(before,self.read('receipt.json'))
        self.step('reconcile',observed=self.observation(True),retry='r'*2000)
        self.assertEqual(self.read('receipt.json')['status'],'ready')

    def test_personal_recovery_is_not_retained(self):
        self.pair('demo')
        source = self.home/'.agents/skills/demo'
        action = dict(kind='skill_backup',source=str(source),reason='fixture',
                      confirmed_scope=str(source.parent),dependency_reviewed=True,evidence=['fixture'])
        self.plan(action)
        self.step()
        old = self.folder,self.run
        backup = self.read('plan.json')['actions'][0]['recovery']
        self.rescan()
        self.assertEqual(self.read('audit.json')['actions'],{})
        self.assertNotIn(backup,[r['source'] for r in self.read('findings.json')['items']])
        spec = self.root/'nested.json'
        spec.write_text(json.dumps(dict(actions=[dict(action,source=backup)],comments=[])))
        self.cli('workflow','preview','--run',self.run,'--spec',spec,ok=False)
        self.folder,self.run = old
        self.step('undo')
        self.assertTrue((source/'SKILL.md').exists())

    def test_repeated_link_per_line(self):
        (self.project/'AGENTS.md').write_text('[a](gone.md) [b](gone.md)\n[c](gone.md)\n')
        self.rescan()
        rows = [r for r in self.read('findings.json')['items'] if r['title']=='Missing route target']
        self.assertEqual(len(rows),2)
        self.assertNotEqual(rows[0]['source'],rows[1]['source'])

    def test_explicit_links_skip_managed_runs(self):
        run = self.project/'runs/r1'
        run.mkdir(parents=True)
        for name in ('.run.json','state.json','hidden.md','conditional.md'):
            (run/name).write_text('{}')
        (self.project/'AGENTS.md').write_text('Read runs/r1/hidden.md.\nIf needed, read runs/r1/conditional.md.\nRead public.md.')
        (self.project/'public.md').write_text('ordinary')
        with patch('routes.read_bytes',wraps=routes.read_bytes) as reader:
            routes.route_inventory(self.project,finding)
        paths = [call.args[0] for call in reader.call_args_list]
        self.assertIn(self.project/'public.md', paths)
        self.assertFalse(any(p.is_relative_to(run) for p in paths))
        (run/'AGENTS.md').write_text('Read hidden.md.')
        self.assertIn('hidden.md',str(routes.route_inventory(run,finding)))

    def test_distinct_variants_bounded_lookup(self):
        folders = []
        for end in (100,200):
            for i in range(len(folders),end):
                folder = self.project/'.agents/skills'/f'copy-{i:03}'
                folder.mkdir(parents=True)
                (folder/'SKILL.md').write_text(f'---\nname: demo\n---\n{i}')
                folders.append(folder)
            self.rescan()
            rows = [r for r in self.read('findings.json')['items'] if r['title']=='demo']
            self.assertEqual(len(rows),end)
            size = (self.folder/'findings.json').stat().st_size
            self.assertLess(size,1048576)
            print('Distinct variants',end,'report bytes',size)
            for a,b in ((1,-1),(-1,1)):
                args = ('compare','--run',self.run,'--left',rows[a]['id'],'--right',rows[b]['id'])
                result = json.loads(self.cli('detox',*args).stdout)
                self.assertEqual(result['changed'],['SKILL.md'])
                self.assertEqual(result['left'],rows[a]['source'])
        (folders[1]/'new.txt').touch()
        self.cli('detox',*args,ok=False)

    def test_preparation_interruption(self):
        for stage in ('mkdir','snapshot','proposed'):
            with self.subTest(stage=stage):
                self.project = self.root/stage
                self.project.mkdir()
                self.rescan()
                action = self.edit(stage+'.md')
                self.plan(action)
                injection = """from pathlib import Path
mkdir = Path.mkdir
write = local_ops.write_exclusive
def new_dir(path,*args,**kwargs):
    mkdir(path,*args,**kwargs)
    if path.name.startswith('.codex-detox-recovery-') and stage=='mkdir':
        os._exit(76)
def new_file(path,*args,**kwargs):
    write(path,*args,**kwargs)
    if path.name == stage:
        os._exit(76)
Path.mkdir = new_dir
local_ops.write_exclusive = new_file"""
                result = self.step(ok=False, inject='stage='+repr(stage)+chr(10)+injection)
                self.assertEqual(result.returncode,76)
                step = self.read('receipt.json')['steps'][0]
                self.assertEqual(step.get('phase'),'preparing')
                recovery = Path(step['recovery'])
                if stage=='mkdir':
                    other = recovery/'unknown'
                    other.write_text('keep')
                    self.assertIn('Unverified preparation',self.step(ok=False).stderr)
                    self.step('undo',ok=False)
                    self.assertEqual(other.read_text(),'keep')
                    self.assertNotEqual(self.read('receipt.json')['status'],'restored')
                    # Simulate an operator preserving the unverified directory elsewhere.
                    recovery.rename(self.root/'preserved')
                    self.step('undo')
                else:
                    self.step()
                    self.step('undo')
                self.assertEqual(Path(action['source']).read_text(),'Original reviewed rule.\n')

    def competing_writer(self, module, command, target, args, contender):
        """Pause a real writer just before publication, then issue a rival command."""
        marker = self.root/'paused'
        release = self.root/'continue'
        program = """import sys,time
from pathlib import Path
sys.path.insert(0,sys.argv.pop(1))
import detox,workflow,review
module, target, marker, release = sys.argv[1:5]
del sys.argv[1:5]
owner = review if module=='detox' else workflow
original = owner.save
def delayed(path, *args, **kwargs):
    if path.name == target:
        Path(marker).touch()
        for _ in range(1000):
            if Path(release).exists(): break
            time.sleep(.02)
        else: raise RuntimeError('contender timed out')
    return original(path,*args,**kwargs)
owner.save = delayed
getattr(sys.modules[module], 'main')()"""
        argv = [sys.executable,'-B','-c',program,str(fixture.SCRIPTS),module,target,str(marker),
                str(release),command,'--run',self.run,*map(str,args)]
        proc = subprocess.Popen(argv,env=self.env,stdout=subprocess.PIPE,stderr=subprocess.PIPE,text=True)
        try:
            for _ in range(500):
                if marker.exists() or proc.poll() is not None:
                    break
                time.sleep(.02)
            self.assertTrue(marker.exists())
            contender()
        finally:
            release.touch()
            out,err = proc.communicate(timeout=30)
        self.assertEqual(proc.returncode,0,err)
        return out

    def test_concurrent_previews(self):
        first, second = self.root/'first.json', self.root/'second.json'
        for path in first,second:
            path.write_text(json.dumps(dict(actions=[self.host()],comments=[path.stem])))
        def rival():
            self.cli('workflow','preview','--run',self.run,'--spec',second,ok=False)
        result = self.competing_writer('workflow','preview','plan.json',['--spec',first],rival)
        rival()
        again = self.cli('workflow','preview','--run',self.run,'--spec',first)
        self.assertEqual(result.split()[-1],again.stdout.split()[-1])
        self.assertEqual(self.read('plan.json')['comments'],['first'])

    def test_concurrent_reports(self):
        one = dict(area='Interface',id='one',title='First',origin='export',source='sample',
                   observed_at='2026-01-01',window='week',coverage='sample',metadata={})
        a,b,c = [self.root/f'{name}.json' for name in 'abc']
        a.write_text(json.dumps([one]))
        b.write_text(json.dumps([dict(one,id='two',title='Second')]))
        c.write_text(json.dumps([dict(area='Skills',title='Third',detail='Fixture')]))
        def rival():
            for command,path in [('observe',b),('annotate',c)]:
                self.cli('detox',command,'--run',self.run,'--notes',path,ok=False)
        self.competing_writer('detox','observe','findings.json',['--notes',a],rival)
        for command,path in [('observe',b),('annotate',c)]:
            self.cli('detox',command,'--run',self.run,'--notes',path)
        self.assertEqual([r['id'] for r in self.read('observations.json')],['one','two'])
        rows = self.read('findings.json')['items'][-3:]
        self.assertEqual([r['title'] for r in rows],['First','Second','Third'])
        page = (self.folder/'report.html').read_text(encoding='utf-8')
        for row in rows:
            self.assertIn(row['id'],page)
