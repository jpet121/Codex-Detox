"""Exercise public commands on disposable scopes; providers below are fixtures."""
import json
import os
import subprocess
import sys
import tempfile
import unittest
from datetime import datetime, timezone, timedelta
from pathlib import Path

SCRIPTS=Path(__file__).resolve().parents[1]/'scripts'


class WorkflowTests(unittest.TestCase):
    def setUp(self):
        temp=tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.root=Path(temp.name).resolve()
        self.project=self.root/'project';self.project.mkdir()
        self.home=self.root/'home';self.home.mkdir()
        self.env={k:v for k,v in os.environ.items() if not k.startswith('GIT_')}
        self.env.update(HOME=str(self.home),USERPROFILE=str(self.home),CODEX_HOME=str(self.home/'.codex'),PYTHONDONTWRITEBYTECODE='1',PYTHONIOENCODING='utf-8')
        self.run=Path(self.cli('detox','scan','--project',self.project).stdout.strip()).parent.name
        self.folder=self.home/'.codex/detox-runs'/self.run

    def cli(self, script, *args, ok=True, inject=None, cwd=None):
        command=[sys.executable,'-B',str(SCRIPTS/(script+'.py'))]
        if inject:
            entry='import detox,journal\n'+inject+'\ndetox.main()' if script=='detox' else 'import workflow,local_ops\n'+inject+'\nworkflow.main()'
            command=[sys.executable,'-B','-c','import sys,os;sys.path.insert(0,sys.argv.pop(1));'+entry,str(SCRIPTS)]
        result=subprocess.run(command+list(map(str,args)),env=self.env,capture_output=True,text=True,encoding='utf-8',cwd=cwd)
        self.assertEqual(result.returncode==0,ok,(result.stdout,result.stderr))
        return result

    def plan(self, *actions):
        spec=self.root/'spec.json';spec.write_text(json.dumps(dict(actions=actions,comments=['Reviewed exact fixture plan'])))
        result=self.cli('workflow','preview','--run',self.run,'--spec',spec)
        self.token=result.stdout.split()[-1]

    def step(self, command='next', **kwargs):
        args=['--run',self.run,'--confirm',self.token,'--approval-ref','fixture test author exact-plan decision']
        if 'observed' in kwargs:
            args+=['--observed',kwargs.pop('observed')]
        if 'retry' in kwargs:
            args+=['--retry-decision-ref',kwargs.pop('retry')]
        return self.cli('workflow',command,*args,**kwargs)

    def edit(self, name='AGENTS.md', kind='edit'):
        source=self.project/name
        if kind=='edit':
            source.write_text('Original reviewed rule.\n')
        proposed=self.root/(name.replace('/','-')+'.new');proposed.write_text('New reviewed rule.\n')
        return dict(kind=kind,source=str(source),proposed_file=str(proposed),reason='Specific fixture route repair')

    @staticmethod
    def host():
        return dict(kind='host',provider='fixture-provider',id='task-1',control='fixture-enable-only',before=dict(title='Review',enabled=True),after=dict(enabled=False),reason='Fixture pause',recovery='Same-provider observed resume, separately authorized')

    def observation(self, enabled, **changes):
        value=dict(provider='fixture-provider',id='task-1',origin='live',observed_at=datetime.now(timezone.utc).isoformat(),source='FIXTURE response, no actual provider call',state=dict(title='Review',enabled=enabled))
        value.update(changes)
        path=self.root/'observation.json';path.write_text(json.dumps(value))
        return path

    def pair(self, name):
        for base in [self.home,self.project]:
            path=base/'.agents/skills'/name;path.mkdir(parents=True)
            (path/'SKILL.md').write_text(f'---\nname: {name}\n---\nFixture {name}.\n')
            (path/'assets').mkdir();(path/'assets/sample.bin').write_bytes(bytes(range(16)))
        return self.project/'.agents/skills'/name

    def rescan(self):
        self.folder=Path(self.cli('detox','scan','--project',self.project).stdout.strip()).parent
        self.run=self.folder.name
        return self.folder

    @staticmethod
    def interrupted_move(condition='True', before=False, code=75):
        stop=f'    if {condition}:os._exit({code})'
        rename='    real(src,dst)'
        body=[stop,rename] if before else [rename,stop]
        return '\n'.join(['real=local_ops.move','def stopping(src,dst):',*body,'local_ops.move=stopping'])

    def large_hosts(self, count=8):
        actions=[]
        for index in range(count):
            action=self.host();action['id']=f'large-{index}'
            action['before']['retained']='x'*90000
            actions.append(action)
        self.plan(*actions)
        return actions

    def history_values(self, record):
        values=[];head=record['observation_head']
        while head:
            self.assertEqual(Path(head).name,head)
            self.assertLess(len(values),1000,'Observation chain cycles')
            event=json.loads((self.folder/'receipt-observations'/head).read_text())
            values.append(event['observation']);head=event['previous']
        return list(reversed(values))

    def test_large_host_history_remains_readable_and_lossless(self):
        actions=self.large_hosts()
        for action in actions:
            self.step(observed=self.observation(True,id=action['id'],state=action['before']))
            self.step('reconcile',observed=self.observation(False,id=action['id'],state=dict(action['before'],enabled=False)))
        record=json.loads((self.folder/'receipt.json').read_text())
        self.assertEqual((record['status'],record['cursor']),('complete',8))
        self.assertLessEqual((self.folder/'receipt.json').stat().st_size,1048576)
        self.cli('detox','status','--run',self.run)
        values=self.history_values(record)
        self.assertEqual(len(values),16)
        self.assertEqual([v['state']['enabled'] for v in values],[True,False]*8)
        self.assertEqual({v['state']['retained'] for v in values},{'x'*90000})

    def test_oversized_legacy_receipt_migrates_losslessly(self):
        actions=self.large_hosts()
        observations=[]
        for index,action in enumerate(actions[:6]):
            for enabled in [True,False]:
                observations.append(dict(provider=action['provider'],id=action['id'],origin='live',observed_at=datetime.now(timezone.utc).isoformat(),source='Legacy synthetic observation; no account call',state=dict(action['before'],enabled=enabled),attempt=f'legacy-{index}'))
        plan=json.loads((self.folder/'plan.json').read_text())
        record=dict(format=plan['format'],plan_hash=self.token,project=str(self.project),approval_ref='legacy fixture approval',status='ready',cursor=6,
                    steps=[dict(phase='done',attempt=f'legacy-{i}') for i in range(6)]+[{},{}],observations=observations,completed=list(range(6)),pending=None,skipped=[],preflight_complete=True)
        receipt=self.folder/'receipt.json';raw=json.dumps(record,ensure_ascii=False,indent=2).encode('utf-8');receipt.write_bytes(raw)
        self.assertGreater(len(raw),1048576)
        action=actions[6];before=self.observation(True,id=action['id'],state=action['before'])
        injection="""import observations
real=observations.save
def failing(path,value,**kwargs):
    if path.name=='receipt.json':raise OSError('fixture migration commit failure')
    return real(path,value,**kwargs)
observations.save=failing"""
        result=self.step(ok=False,observed=before,inject=injection)
        self.assertNotIn('dispatch_granted',result.stdout)
        self.assertEqual(receipt.read_bytes(),raw)
        for action in actions[6:]:
            self.step(observed=self.observation(True,id=action['id'],state=action['before']))
            self.step('reconcile',observed=self.observation(False,id=action['id'],state=dict(action['before'],enabled=False)))
        current=json.loads(receipt.read_text())
        self.assertEqual(current['status'],'complete')
        self.assertEqual(Path(current['legacy_receipt_archive']).read_bytes(),raw)
        self.assertEqual(self.history_values(current)[:12],observations)
        self.assertEqual(len(self.history_values(current)),16)
        self.cli('detox','status','--run',self.run)

    def test_failed_admission_persistence_never_grants_dispatch(self):
        action=self.large_hosts(count=1)[0]
        injection="""real=workflow.save
def failing(path,value,**kwargs):
    if path.name=='receipt.json' and value.get('status')=='awaiting-provider':raise OSError('fixture admission commit failure')
    return real(path,value,**kwargs)
workflow.save=failing"""
        result=self.step(ok=False,observed=self.observation(True,id=action['id'],state=action['before']),inject=injection)
        self.assertNotIn('dispatch_granted',result.stdout)
        record=json.loads((self.folder/'receipt.json').read_text())
        self.assertEqual(record['status'],'blocked')
        self.assertEqual(self.history_values(record)[0]['state'],action['before'])
        self.step(ok=False,observed=self.observation(True,id=action['id'],state=action['before']))
        self.step('reconcile',observed=self.observation(False,id=action['id'],state=dict(action['before'],enabled=False)))
        self.assertEqual(json.loads((self.folder/'receipt.json').read_text())['status'],'complete')

    def test_exit_during_observation_commit_preserves_evidence_and_retry(self):
        for after in [False,True]:
            self.rescan();action=self.large_hosts(count=1)[0]
            stop="    if dst.parent.name=='receipt-observations':os._exit(76)"
            rename='    real(src,dst)'
            body=[rename,stop] if after else [stop,rename]
            injection='\n'.join(['import core','real=core.exclusive_move','def stopping(src,dst):',*body,'core.exclusive_move=stopping'])
            result=self.step(ok=False,observed=self.observation(True,id=action['id'],state=action['before']),inject=injection)
            self.assertNotIn('dispatch_granted',result.stdout)
            self.assertEqual(json.loads((self.folder/'receipt.json').read_text())['status'],'ready')
            history=self.folder/'receipt-observations'
            preserved={p.name:p.read_bytes() for p in history.iterdir()}
            granted=json.loads(self.step(observed=self.observation(True,id=action['id'],state=action['before'])).stdout)
            self.assertIs(granted['dispatch_granted'],True)
            self.step('reconcile',observed=self.observation(False,id=action['id'],state=dict(action['before'],enabled=False)))
            for name,data in preserved.items():
                self.assertEqual((history/name).read_bytes(),data)
            record=json.loads((self.folder/'receipt.json').read_text())
            self.assertEqual(record['status'],'complete')
            self.assertEqual(len(self.history_values(record)),2)

    def test_unicode_record_overflow_preserves_previous_bytes(self):
        target=self.root/'private.json';original=b'{"previous":true}';target.write_bytes(original)
        code="import sys;sys.path.insert(0,sys.argv[1]);from core import save;from pathlib import Path;save(Path(sys.argv[2]),{'value':'\\u00e9'*600000})"
        result=subprocess.run([sys.executable,'-B','-c',code,str(SCRIPTS),str(target)],env=self.env,capture_output=True)
        self.assertNotEqual(result.returncode,0)
        self.assertEqual(target.read_bytes(),original)
        self.assertFalse(list(self.root.glob('.record-*')))

    def test_exact_record_byte_bound_roundtrip_and_one_above(self):
        target=self.root/'exact.json'
        code="""import sys,json
sys.path.insert(0,sys.argv[1])
from core import save,load
from pathlib import Path
path=Path(sys.argv[2]);overhead=len(json.dumps({'s':''},ensure_ascii=False,indent=2).encode('utf-8'))
value={'s':'x'*(1048576-overhead)}
save(path,value)
assert load(path)==value
try:save(path,{'s':value['s']+'x'})
except ValueError:pass
else:sys.exit(5)
"""
        result=subprocess.run([sys.executable,'-B','-c',code,str(SCRIPTS),str(target)],env=self.env,capture_output=True)
        self.assertEqual(result.returncode,0,result.stderr)
        self.assertEqual(target.stat().st_size,1048576)

    def test_report_embeds_utf8_assets_exactly(self):
        report=(self.folder/'report.html').read_text(encoding='utf-8')
        for name in ['report.css','report.js']:
            expected=(SCRIPTS.parent/'assets'/name).read_text(encoding='utf-8')
            self.assertIn(expected,report)

    def test_offline_first_audit_and_missing_scope(self):
        self.assertFalse(list(self.project.iterdir()))
        data=json.loads((self.folder/'findings.json').read_text())
        self.assertEqual({f['area'] for f in data['items']},{'Skills','Memory','Connectors','Schedules','Interface'})
        self.cli('detox','scan','--project',self.root/'absent',ok=False)
        self.assertEqual(json.loads(self.cli('detox','latest').stdout)['run'],self.run)

    def test_instruction_routes_preserve_literal_evidence(self):
        target=self.project/'route with spaces.md';target.write_text('Existing guidance.\n')
        instruction=self.project/'AGENTS.md'
        instruction.write_text('[Angle](<route with spaces.md>)\n[Encoded](route%20with%20spaces.md#section)\n[Missing](<missing%20route.md#part>)\n[Remote](https://example.invalid/route)\n[Section](#section)\n')
        self.rescan()
        rows=json.loads((self.folder/'findings.json').read_text(encoding='utf-8'))['items']
        missing=[row for row in rows if row['title']=='Missing route target']
        self.assertEqual(len(missing),1)
        self.assertEqual(missing[0]['source'],f'{instruction}:3')
        self.assertEqual(missing[0]['detail'],f'{instruction}:3 → <missing%20route.md#part>')

    def test_instruction_route_whitespace_and_unmatched_delimiters(self):
        (self.project/'existing.md').write_text('Existing guidance.\n')
        (self.project/'route with spaces.md').write_text('Other guidance.\n')
        instruction=self.project/'AGENTS.md'
        instruction.write_text('[Plain]( existing.md )\n[Angle]( <route with spaces.md> )\n[Encoded]( route%20with%20spaces.md#section )\n[Remote]( https://example.invalid/route )\n[Section]( #section )\n[Missing]( <missing%20route.md#part> )\n[Unmatched]( <existing.md )\n')
        self.rescan()
        rows=json.loads((self.folder/'findings.json').read_text(encoding='utf-8'))['items']
        missing=[row for row in rows if row['title']=='Missing route target']
        self.assertEqual(len(missing),2)
        self.assertEqual([(row['source'],row['detail']) for row in missing],[(f'{instruction}:6',f'{instruction}:6 →  <missing%20route.md#part> '),(f'{instruction}:7',f'{instruction}:7 →  <existing.md ')])

    def test_edit_create_roundtrip_preserves_original(self):
        edit=self.edit();create=self.edit('routing.md','create')
        self.plan(edit,create)
        self.step();self.step()
        self.assertEqual((self.project/'AGENTS.md').read_text(),'New reviewed rule.\n')
        self.assertTrue((self.project/'routing.md').exists())
        self.step('undo');self.step('undo')
        self.assertEqual((self.project/'AGENTS.md').read_text(),'Original reviewed rule.\n')
        self.assertFalse((self.project/'routing.md').exists())

    def test_stale_second_local_blocks_first(self):
        first=self.edit();second=self.edit('other.md')
        self.plan(first,second)
        (self.project/'other.md').write_text('External changed rule')
        self.step(ok=False)
        self.assertEqual((self.project/'AGENTS.md').read_text(),'Original reviewed rule.\n')

    def test_oversized_private_plan_refused_before_save(self):
        action=self.edit()
        Path(action['proposed_file']).write_bytes(b'x'*600000)
        spec=self.root/'large-spec.json';spec.write_text(json.dumps(dict(actions=[action],comments=[])))
        result=subprocess.run([sys.executable,'-B',str(SCRIPTS/'workflow.py'),'preview','--run',self.run,'--spec',str(spec)],env=self.env,capture_output=True)
        self.assertNotEqual(result.returncode,0)
        self.assertFalse((self.folder/'plan.json').exists())
        self.assertEqual((self.project/'AGENTS.md').read_text(),'Original reviewed rule.\n')

    def test_edit_race_after_check_preserves_writer(self):
        self.plan(self.edit())
        self.step(ok=False,inject="""real=local_ops.move
def racing(src,dst):
    if src.name=='AGENTS.md':src.write_text('Intervening writer')
    real(src,dst)
local_ops.move=racing""")
        self.assertEqual((self.project/'AGENTS.md').read_text(),'Intervening writer')
        self.assertEqual(json.loads((self.folder/'receipt.json').read_text())['status'],'blocked')

    def test_occupied_publication_refuses_overwrite(self):
        self.plan(self.edit())
        self.step(ok=False,inject="""real=local_ops.move
def racing(src,dst):
    if src.name=='proposed':dst.write_text('New occupant')
    real(src,dst)
local_ops.move=racing""")
        self.assertEqual((self.project/'AGENTS.md').read_text(),'New occupant')
        plan=json.loads((self.folder/'plan.json').read_text())
        self.assertEqual((Path(plan['actions'][0]['recovery'])/'captured').read_text(),'Original reviewed rule.\n')

    def test_captured_old_handle_drift_stops_later_write(self):
        self.plan(self.edit(),self.edit('later.md','create'))
        self.step(ok=False,inject="""real=local_ops.move
def racing(src,dst):
    real(src,dst)
    if src.name=='proposed':(src.parent/'captured').write_text('Old handle changed object')
local_ops.move=racing""")
        self.assertFalse((self.project/'later.md').exists())
        plan=json.loads((self.folder/'plan.json').read_text())
        self.assertEqual((Path(plan['actions'][0]['recovery'])/'captured').read_text(),'Old handle changed object')

    def test_exit_after_capture_and_publication_resumes(self):
        self.plan(self.edit())
        self.step(ok=False,inject=self.interrupted_move('True', before=False, code=77))
        self.assertFalse((self.project/'AGENTS.md').exists())
        self.step(ok=False,inject=self.interrupted_move('True', before=False, code=78))
        self.step();self.step('undo')
        self.assertEqual((self.project/'AGENTS.md').read_text(),'Original reviewed rule.\n')

    def test_later_edit_prevents_undo(self):
        self.plan(self.edit());self.step()
        (self.project/'AGENTS.md').write_text('Later user edit')
        self.step('undo',ok=False)
        self.assertEqual((self.project/'AGENTS.md').read_text(),'Later user edit')

    def test_nonduplicate_skill_backup_and_restore(self):
        source=self.project/'.agents/skills/obsolete';source.mkdir(parents=True)
        (source/'SKILL.md').write_text('---\nname: obsolete\n---\nA distinct local rule.\n')
        action=dict(kind='skill_backup',source=str(source),reason='Fixture evidence shows replaced workflow',confirmed_scope=str(source.parent),dependency_reviewed=True,evidence=['fixture independent overlap review'])
        self.plan(action);self.step()
        self.assertFalse(source.exists())
        self.step('undo');self.step('undo')
        self.assertIn('distinct local rule',(source/'SKILL.md').read_text())

    def test_repeated_skill_undo_preserves_later_manual_move(self):
        source=self.pair('moved-after-undo')
        self.plan(dict(kind='skill_backup',source=str(source),reason='Fixture reviewed backup',confirmed_scope=str(source.parent),dependency_reviewed=True,evidence=['fixture dependency review']))
        self.step();self.step('undo')
        action=json.loads((self.folder/'plan.json').read_text())['actions'][0]
        recovery=Path(action['recovery'])
        source.rename(recovery)
        self.step('undo',ok=False)
        self.assertFalse(source.exists())
        self.assertEqual((recovery/'assets/sample.bin').read_bytes(),bytes(range(16)))

    def test_mixed_plan_pending_and_reconciliation(self):
        self.plan(self.edit(),self.host(),self.edit('later.md','create'))
        self.step()
        granted=json.loads(self.step(observed=self.observation(True)).stdout)
        self.assertIs(granted['dispatch_granted'],True)
        self.step(ok=False)
        self.assertFalse((self.project/'later.md').exists())
        self.step('reconcile',observed=self.observation(False))
        self.step()
        self.assertTrue((self.project/'later.md').exists())
        record=json.loads((self.folder/'receipt.json').read_text())
        self.assertEqual(record['status'],'complete')
        self.assertEqual(record['observations'][-1]['causation'],'not established')

    def test_unchanged_host_requires_actual_retry_decision(self):
        self.plan(self.host())
        self.step(observed=self.observation(True))
        self.step('reconcile',observed=self.observation(True))
        self.step(ok=False,observed=self.observation(True))
        self.step('reconcile',observed=self.observation(True),retry='fixture actual retry decision')
        self.assertIs(json.loads(self.step(observed=self.observation(True)).stdout)['dispatch_granted'],True)

    def test_stale_export_drift_boolean_cannot_dispatch(self):
        self.plan(self.host())
        self.step(ok=False,observed=self.observation(True,origin='export'))
        old=(datetime.now(timezone.utc)-timedelta(minutes=10)).isoformat()
        self.step(ok=False,observed=self.observation(True,observed_at=old))
        self.step(ok=False,observed=self.observation(1))
        result=self.step(observed=self.observation(True))
        self.assertIn('dispatch_granted',result.stdout)

    def test_two_resumptions_only_one_dispatch_admission(self):
        self.plan(self.host())
        observed=self.observation(True)
        argv=[sys.executable,'-B',str(SCRIPTS/'workflow.py'),'next','--run',self.run,'--confirm',self.token,'--approval-ref','fixture actual approval','--observed',str(observed)]
        processes=[subprocess.Popen(argv,env=self.env,stdout=subprocess.PIPE,stderr=subprocess.PIPE,text=True) for i in range(2)]
        outputs=[p.communicate() for p in processes]
        self.assertEqual(sum('"dispatch_granted": true' in out for out,err in outputs),1)
        self.step(ok=False,observed=observed)

    def test_host_pending_fences_schedule_compatibility(self):
        self.plan(self.host());self.step(observed=self.observation(True))
        observed=self.root/'schedule.json';observed.write_text(json.dumps(dict(id='other',title='Other',enabled=True)))
        token=self.cli('schedules','preview','--run',self.run,'--observed',observed).stdout.split()[-1]
        self.cli('schedules','prepare','--run',self.run,'--observed',observed,'--confirm',token,ok=False)

    def test_metadata_redaction_and_hostile_note(self):
        notes=self.root/'notes.json';notes.write_text(json.dumps([dict(area='Memory',title='Hostile source',detail='</script><script>fetch("https://bad.invalid")</script>')]))
        self.cli('detox','annotate','--run',self.run,'--notes',notes)
        page=(self.folder/'report.html').read_text()
        self.assertNotIn('</script><script>fetch',page)
        payload=dict(area='Interface',id='chat-1',title='Fixture',origin='export',source='fixture metadata',observed_at='2026-01-01T00:00:00Z',window='30 days',coverage='one fixture row',metadata=dict(body='private'))
        notes.write_text(json.dumps([payload]))
        self.cli('detox','observe','--run',self.run,'--notes',notes,ok=False)
        payload['metadata']=dict(scheduled=True,updated_at='2026-01-01T00:00:00Z')
        notes.write_text(json.dumps([payload]));self.cli('detox','observe','--run',self.run,'--notes',notes)
        self.assertEqual(json.loads((self.folder/'observations.json').read_text())[0]['origin'],'export')

    def test_create_collision_and_overlap_rejected(self):
        create=self.edit('new.md','create');self.plan(create)
        (self.project/'new.md').write_text('Unrelated new occupant')
        self.step(ok=False)
        self.assertEqual((self.project/'new.md').read_text(),'Unrelated new occupant')
        spec=self.root/'overlap.json';spec.write_text(json.dumps(dict(actions=[create,create],comments=[])))
        self.cli('workflow','preview','--run',self.run,'--spec',spec,ok=False)

    def test_undo_exit_after_restoration_and_later_edit(self):
        self.plan(self.edit());self.step()
        self.step('undo',ok=False,inject=self.interrupted_move("src.name == 'captured'", before=False, code=79))
        self.step('undo')
        (self.project/'AGENTS.md').write_text('Newer rule after restore')
        self.step('undo',ok=False)
        self.assertEqual((self.project/'AGENTS.md').read_text(),'Newer rule after restore')

    def test_unknown_provider_state_holds_later_local(self):
        self.plan(self.host(),self.edit('later.md','create'))
        self.step(observed=self.observation(True))
        self.step('reconcile',observed=self.observation(False,state=dict(title='Externally renamed',enabled=False)))
        self.step(ok=False)
        self.assertFalse((self.project/'later.md').exists())
        self.assertEqual(json.loads((self.folder/'receipt.json').read_text())['cursor'],0)

    def test_rich_archive_binds_unchecked_comments(self):
        for base in [self.home,self.project]:
            skill=base/'.agents/skills/pair';skill.mkdir(parents=True)
            (skill/'SKILL.md').write_text('---\nname: pair\n---\nFixture rule.\n')
        folder=Path(self.cli('detox','scan','--project',self.project).stdout.strip()).parent
        data=json.loads((folder/'findings.json').read_text());key=next(iter(json.loads((folder/'audit.json').read_text())['actions']))
        other=next(f['id'] for f in data['items'] if f['id']!=key)
        payload=dict(format='codex-detox-review-v2',run=folder.name,findings_revision=data['revision'],purpose='review-selection',approval=None,items=[dict(id=key,action='Archive project copy')],comments=[dict(id=other,text='Unchecked note')])
        selected=self.root/'rich.json';selected.write_text(json.dumps(payload))
        preview=self.cli('detox','preview','--run',folder.name,'--selection',selected)
        self.assertIn('Unchecked note',preview.stdout);token=preview.stdout.split()[-1]
        payload['comments'][0]['text']='Changed review intent';selected.write_text(json.dumps(payload))
        self.cli('detox','apply','--run',folder.name,'--selection',selected,'--confirm',token,ok=False)
        payload['comments'][0]['text']='Unchecked note';selected.write_text(json.dumps(payload))
        self.cli('detox','apply','--run',folder.name,'--selection',selected,'--confirm',token)
        self.cli('detox','undo','--run',folder.name,'--confirm',token)
        self.assertTrue((self.project/'.agents/skills/pair/SKILL.md').exists())

    def test_repeated_observation_rejected_without_overwriting_report(self):
        note=dict(area='Interface',id='one',title='Known export',origin='export',source='fixture',observed_at='2026-01-01T00:00:00Z',window='one row',coverage='scoped',metadata={})
        path=self.root/'observations.json';path.write_text(json.dumps([note]))
        self.cli('detox','observe','--run',self.run,'--notes',path)
        before=(self.folder/'findings.json').read_bytes()
        self.cli('detox','observe','--run',self.run,'--notes',path,ok=False)
        self.assertEqual((self.folder/'findings.json').read_bytes(),before)

    def test_mixed_archive_preflight_and_authorized_undo(self):
        for name in ['alpha','beta']:
            for base in [self.home,self.project]:
                skill=base/'.agents/skills'/name;skill.mkdir(parents=True)
                (skill/'SKILL.md').write_text(f'---\nname: {name}\n---\nRule for {name}.\n')
        self.folder=Path(self.cli('detox','scan','--project',self.project).stdout.strip()).parent
        self.run=self.folder.name
        ids=list(json.loads((self.folder/'audit.json').read_text())['actions'])
        self.plan(*[dict(kind='archive',id=key,reason='Exact fixture duplicate') for key in ids])
        beta=self.project/'.agents/skills/beta/SKILL.md';original=beta.read_text();beta.write_text('Changed second bundle')
        self.step(ok=False)
        self.assertTrue((self.project/'.agents/skills/alpha/SKILL.md').exists())
        beta.write_text(original)
        self.step();self.step()
        self.assertFalse((self.project/'.agents/skills/alpha').exists())
        self.step('undo')
        self.assertEqual(beta.read_text(),original)

    def test_mixed_archive_kept_dependency_fences_another_plan(self):
        for base in [self.home,self.project]:
            skill=base/'.agents/skills/shared';skill.mkdir(parents=True)
            (skill/'SKILL.md').write_text('---\nname: shared\n---\nRetained fixture.\n')
        self.folder=Path(self.cli('detox','scan','--project',self.project).stdout.strip()).parent;self.run=self.folder.name
        key=next(iter(json.loads((self.folder/'audit.json').read_text())['actions']))
        self.plan(dict(kind='archive',id=key,reason='Fixture duplicate'),self.host(),self.edit('later.md','create'))
        self.step();self.step(observed=self.observation(True))
        retained=self.home/'.agents/skills/shared'
        other=self.root/'other';other.mkdir()
        folder=Path(self.cli('detox','scan','--project',other).stdout.strip()).parent
        spec=self.root/'other-spec.json';spec.write_text(json.dumps(dict(actions=[dict(kind='skill_backup',source=str(retained),reason='Explicit fixture removal proposal',confirmed_scope=str(retained.parent),dependency_reviewed=True,evidence=['fixture evidence'])],comments=[])))
        token=self.cli('workflow','preview','--run',folder.name,'--spec',spec).stdout.split()[-1]
        self.cli('workflow','next','--run',folder.name,'--confirm',token,'--approval-ref','fixture exact decision',ok=False)
        self.assertTrue(retained.exists())
        self.assertFalse((self.project/'later.md').exists())

    def test_direct_undo_interrupted_edit_capture(self):
        self.plan(self.edit())
        self.step(ok=False,inject=self.interrupted_move("dst.name == 'captured'", before=False, code=75))
        self.step('undo');self.step('undo')
        self.assertEqual((self.project/'AGENTS.md').read_text(),'Original reviewed rule.\n')
        self.step(ok=False)

    def test_direct_undo_interrupted_edit_publish(self):
        self.plan(self.edit())
        self.step(ok=False,inject=self.interrupted_move("src.name == 'proposed'", before=False, code=75))
        self.step('undo')
        self.assertEqual((self.project/'AGENTS.md').read_text(),'Original reviewed rule.\n')

    def test_direct_undo_interrupted_create_publish(self):
        self.plan(self.edit('new.md','create'))
        self.step(ok=False,inject=self.interrupted_move("src.name == 'proposed'", before=False, code=75))
        self.step('undo');self.step('undo')
        self.assertFalse((self.project/'new.md').exists())

    def test_direct_undo_interrupted_nonduplicate_backup(self):
        source=self.project/'.agents/skills/obsolete';source.mkdir(parents=True)
        (source/'SKILL.md').write_text('---\nname: obsolete\n---\nDistinct rule.\n')
        self.plan(dict(kind='skill_backup',source=str(source),reason='Fixture replacement evidence',confirmed_scope=str(source.parent),dependency_reviewed=True,evidence=['explicit fixture evidence']))
        self.step(ok=False,inject=self.interrupted_move('True', before=False, code=75))
        self.step('undo')
        self.assertEqual((source/'SKILL.md').read_text(),'---\nname: obsolete\n---\nDistinct rule.\n')

    def test_direct_undo_interrupted_mixed_archive(self):
        for base in [self.home,self.project]:
            skill=base/'.agents/skills/pair';skill.mkdir(parents=True)
            (skill/'SKILL.md').write_text('---\nname: pair\n---\nExact fixture.\n')
        self.folder=Path(self.cli('detox','scan','--project',self.project).stdout.strip()).parent;self.run=self.folder.name
        key=next(iter(json.loads((self.folder/'audit.json').read_text())['actions']))
        self.plan(dict(kind='archive',id=key,reason='Fixture duplicate'),self.edit('later.md','create'))
        self.step(ok=False,inject=self.interrupted_move('True', before=False, code=75))
        self.step('undo')
        self.assertTrue((self.project/'.agents/skills/pair/SKILL.md').exists())
        self.assertFalse((self.project/'later.md').exists())

    def test_undo_completed_then_pending_and_no_later_write(self):
        self.plan(self.edit(),self.edit('second.md','create'),self.edit('later.md','create'))
        self.step()
        self.step(ok=False,inject=self.interrupted_move("src.name == 'proposed'", before=False, code=75))
        self.step('undo')
        self.assertEqual((self.project/'AGENTS.md').read_text(),'Original reviewed rule.\n')
        self.assertFalse((self.project/'second.md').exists())
        self.assertFalse((self.project/'later.md').exists())

    def test_direct_pending_undo_preserves_occupied_source(self):
        self.plan(self.edit())
        self.step(ok=False,inject=self.interrupted_move("dst.name == 'captured'", before=False, code=75))
        (self.project/'AGENTS.md').write_text('New occupant')
        self.step('undo',ok=False)
        self.assertEqual((self.project/'AGENTS.md').read_text(),'New occupant')
        self.assertEqual(json.loads((self.folder/'receipt.json').read_text())['status'],'blocked')
        self.step(ok=False)

    def test_create_undo_new_occupant_keeps_gate_closed(self):
        self.plan(self.edit('new.md','create'));self.step()
        self.step('undo',ok=False,inject="""real=local_ops.move
def racing(src,dst):
    real(src,dst)
    if dst.name=='undo-published':src.write_text('New occupant')
local_ops.move=racing""")
        self.assertEqual((self.project/'new.md').read_text(),'New occupant')
        self.step(ok=False)

    def test_undo_unstarted_stale_plan_preserves_foreign_changes(self):
        self.plan(self.edit(),self.edit('other.md'))
        (self.project/'other.md').write_text('External version')
        self.step(ok=False)
        self.step('undo')
        self.assertEqual((self.project/'other.md').read_text(),'External version')
        self.assertEqual((self.project/'AGENTS.md').read_text(),'Original reviewed rule.\n')

    def test_direct_undo_before_capture_and_before_create_publish(self):
        self.plan(self.edit(),self.edit('new.md','create'))
        self.step(ok=False,inject=self.interrupted_move("dst.name == 'captured'", before=True, code=75))
        self.step('undo')
        self.assertEqual((self.project/'AGENTS.md').read_text(),'Original reviewed rule.\n')
        self.assertFalse((self.project/'new.md').exists())

    def test_direct_create_undo_before_publication(self):
        self.plan(self.edit('new.md','create'))
        self.step(ok=False,inject=self.interrupted_move("src.name == 'proposed'", before=True, code=75))
        self.step('undo');self.step('undo')
        self.assertFalse((self.project/'new.md').exists())

    def test_direct_pending_capture_undo_exit_resumes(self):
        self.plan(self.edit())
        self.step(ok=False,inject=self.interrupted_move("dst.name == 'captured'", before=False, code=75))
        self.step('undo',ok=False,inject=self.interrupted_move("src.name == 'captured'", before=False, code=76))
        self.step('undo')
        self.assertEqual((self.project/'AGENTS.md').read_text(),'Original reviewed rule.\n')

    def test_pending_capture_changed_object_blocks_undo(self):
        self.plan(self.edit())
        self.step(ok=False,inject=self.interrupted_move("dst.name == 'captured'", before=False, code=75))
        action=json.loads((self.folder/'plan.json').read_text())['actions'][0]
        captured=Path(action['recovery'])/'captured';captured.write_text('Changed captured original')
        self.step('undo',ok=False)
        self.assertEqual(captured.read_text(),'Changed captured original')
        self.assertEqual((Path(action['recovery'])/'snapshot').read_text(),'Original reviewed rule.\n')
        self.step(ok=False)

    def test_legacy_partial_undo_ignores_untouched_changed_item(self):
        for name in ['alpha','beta']:
            for base in [self.home,self.project]:
                skill=base/'.agents/skills'/name;skill.mkdir(parents=True)
                (skill/'SKILL.md').write_text(f'---\nname: {name}\n---\nFixture {name}.\n')
        folder=Path(self.cli('detox','scan','--project',self.project).stdout.strip()).parent
        selected=self.cli('detox','select','--run',folder.name,'--item',1,'--item',2).stdout.strip()
        args=['--run',folder.name,'--selection',selected]
        token=self.cli('detox','preview',*args).stdout.split()[-1]
        self.cli('detox','apply',*args,'--confirm',token,ok=False,inject="""real=journal.safe_rename
def failing(src,dst):
    if src.name=='beta':raise OSError('Fixture second move failure')
    real(src,dst)
journal.safe_rename=failing""")
        untouched=self.project/'.agents/skills/beta/SKILL.md';untouched.write_text('External new beta rule')
        self.cli('detox','undo','--run',folder.name,'--confirm',token)
        self.assertTrue((self.project/'.agents/skills/alpha/SKILL.md').exists())
        self.assertEqual(untouched.read_text(),'External new beta rule')

    def test_reconcile_cannot_start_an_unrelated_local_step(self):
        self.plan(self.edit())
        self.step('reconcile',ok=False)
        self.assertEqual((self.project/'AGENTS.md').read_text(),'Original reviewed rule.\n')
        self.step()

    def test_provider_target_gate_is_independent_of_working_directory(self):
        self.plan(self.host());self.step(observed=self.observation(True))
        other=self.root/'other project';other.mkdir()
        folder=Path(self.cli('detox','scan','--project',other).stdout.strip()).parent
        spec=self.root/'other-host.json';spec.write_text(json.dumps(dict(actions=[self.host()],comments=[])))
        token=self.cli('workflow','preview','--run',folder.name,'--spec',spec).stdout.split()[-1]
        self.cli('workflow','next','--run',folder.name,'--confirm',token,'--approval-ref','fixture distinct exact plan','--observed',self.observation(True),cwd=other,ok=False)
        self.assertEqual(json.loads((self.folder/'receipt.json').read_text())['status'],'awaiting-provider')

    def test_unapproved_v2_audit_cannot_get_new_preview(self):
        self.pair('legacy');self.rescan()
        selected=self.cli('detox','select','--run',self.run,'--item',1).stdout.strip()
        path=self.folder/'audit.json';audit=json.loads(path.read_text());audit['version']=2;path.write_text(json.dumps(audit))
        self.cli('detox','preview','--run',self.run,'--selection',selected,ok=False)

    def test_status_distinguishes_current_paths_from_saved_receipt(self):
        source=self.pair('current-status');self.rescan()
        selected=self.cli('detox','select','--run',self.run,'--item',1).stdout.strip()
        args=['--run',self.run,'--selection',selected]
        token=self.cli('detox','preview',*args).stdout.split()[-1]
        self.cli('detox','apply',*args,'--confirm',token)
        audit=json.loads((self.folder/'audit.json').read_text())
        key,action=next(iter(audit['actions'].items()))
        Path(action['backup']).rename(source)
        current=json.loads(self.cli('detox','status','--run',self.run).stdout.split('Current paths: ')[1])
        self.assertEqual(current[key],dict(source='match',backup='absent',keep='match'))
        self.assertEqual(json.loads((self.folder/'receipt.json').read_text())['status'],'applied')

    def test_unapproved_v2_audit_cannot_start_new_apply(self):
        source=self.pair('legacy');self.rescan()
        selected=self.cli('detox','select','--run',self.run,'--item',1).stdout.strip()
        args=['--run',self.run,'--selection',selected]
        token=self.cli('detox','preview',*args).stdout.split()[-1]
        path=self.folder/'audit.json';audit=json.loads(path.read_text());audit['version']=2;path.write_text(json.dumps(audit))
        self.cli('detox','apply',*args,'--confirm',token,ok=False)
        self.assertTrue(source.exists())

    def test_v2_pending_retry_and_undo_without_new_findings_files(self):
        source=self.pair('legacy');self.rescan()
        selected=self.cli('detox','select','--run',self.run,'--item',1).stdout.strip()
        args=['--run',self.run,'--selection',selected]
        token=self.cli('detox','preview',*args).stdout.split()[-1]
        self.cli('detox','apply',*args,'--confirm',token,ok=False,inject="""real=journal.safe_rename
def stopping(src,dst):
    real(src,dst)
    os._exit(75)
journal.safe_rename=stopping""")
        path=self.folder/'audit.json';audit=json.loads(path.read_text());audit['version']=2;path.write_text(json.dumps(audit))
        for name in ['findings.json','run.json','observations.json']:
            (self.folder/name).unlink()
        self.cli('detox','apply',*args,'--confirm',token)
        self.cli('detox','undo','--run',self.run,'--confirm',token)
        self.assertEqual((source/'assets/sample.bin').read_bytes(),bytes(range(16)))


if __name__=='__main__':
    unittest.main()
