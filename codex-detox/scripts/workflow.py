"""One ordered receipt coordinates local helpers and cooperating Codex host calls."""
import argparse
import json
import sys
import uuid
from datetime import datetime, timezone
from pathlib import Path

sys.dont_write_bytecode=True
from core import guarded, run_path, load, load_receipt, save, digest, mutation_scope, fence, object_fields, require_equal, require_items, require_bound, nonempty_text, bounded_text, action_targets, reject_overlaps, append_unique, expect_state, now
from local_ops import prepare_file, prepare_backup, check_operation, publish_file, backup_skill, undo_file, backup_state, file_state, FILE_RESTORED
from journal import validate_location
from observations import store_observation, migrate_observations


def host_action(spec):
    schema={
        'kind':str,
        'provider':str,
        'id':str,
        'control':str,
        'before':dict,
        'after':dict,
        'reason':str,
        'recovery':str}
    object_fields(spec,schema)
    for key in schema.keys()-{'before','after'}:
        nonempty_text(spec[key],1048576)
    require_items(spec['before'])
    require_items(spec['after'])
    if set(spec['after'])-set(spec['before']):
        raise ValueError('Host after-state changes an unbound field')
    if len(json.dumps(spec))>100000:
        raise ValueError('Host plan exceeds bound')
    return spec


def preview(args, folder):
    spec=load(args.spec)
    object_fields(spec,{'actions':list,'comments':list})
    require_items(spec['actions'])
    require_bound(len(spec['actions']),100,'Plan exceeds100 actions')
    for note in spec['comments']:
        bounded_text(note,2000)
    audit=load(folder/'audit.json')
    require_equal(audit.get('version'),3,'Fresh plans require a current audit; old receipts support recovery only')
    project=guarded(Path(audit['project']))
    actions=[]
    for index,item in enumerate(spec['actions']):
        object_fields(item)
        nonempty_text(item.get('reason'),1048576)
        kind=item.get('kind')
        if kind=='host':
            actions.append(host_action(item))
        elif kind=='skill_backup':
            actions.append(prepare_backup(item,project,folder,index))
        elif kind in {'edit','create'}:
            actions.append(prepare_file(item,project,folder,index))
        elif kind=='archive':
            object_fields(item,{'kind':str,'id':str,'reason':str})
            action=load(folder/'audit.json')['actions'][item['id']]
            validate_location(action,project,folder.name,False)
            actions.append(dict(action,kind=kind,reason=item['reason'],run=folder.name))
        else:
            raise ValueError('Unknown action kind')
    reject_overlaps(actions)
    plan=dict(format='codex-detox-plan-v3',run=folder.name,project=str(project),findings_revision=load(folder/'findings.json')['revision'],actions=actions,comments=spec['comments'])
    require_bound(len(json.dumps(plan,ensure_ascii=False,indent=2).encode('utf-8')),1048576,'Plan exceeds private record bound; split the reviewed work')
    path=folder/'plan.json'
    if path.exists():
        require_equal(digest(load(path)),digest(plan),'Plan immutable; use a new audit for changed targets/effects')
    save(path,plan)
    print(json.dumps(plan,indent=2))
    print('Confirmation:',digest(plan))


def reconcile_provider(plan, record, receipt, observed_path, retry):
    index=record['cursor'];action=plan['actions'][index];step=record['steps'][index]
    host_action(action)
    value=load(observed_path)
    object_fields(value,{'provider':str,'id':str,'origin':str,'observed_at':str,'source':str,'state':dict})
    require_equal((value['provider'],value['id'],value['origin']),(action['provider'],action['id'],'live'),'Need matching authoritative live observation')
    nonempty_text(value['source'],1048576)
    timestamp=datetime.fromisoformat(value['observed_at'])
    if timestamp.tzinfo is None or not -30<=(datetime.now(timezone.utc)-timestamp).total_seconds()<=300:
        raise ValueError('Observation stale, naive or implausibly future-dated; reread provider')
    desired=dict(action['before'],**action['after'])
    outcomes={digest(action['before']):'unchanged',digest(desired):'desired'}
    result=outcomes.get(digest(value['state']),'unknown')
    store_observation(record,receipt,dict(value,assessment=result,causation='not established',attempt=step.get('attempt')))
    record.update(status='blocked',error='Unchanged uncertain attempt needs actual retry decision; unknown state remains blocked')
    if result=='desired':
        step.update(phase='done',observed_completion=True)
        append_unique(record['completed'],index)
        record.update(cursor=index+1,pending=None,status='complete' if index+1==len(plan['actions']) else 'ready')
        record.pop('error',None)
        record['skipped']=[]
    elif result=='unchanged' and retry is not None:
        nonempty_text(retry,1048576)
        step['phase']='retry-ready'
        record.update(status='ready',pending=None,retry_decision_ref=retry)
        record.pop('error',None)
    save(receipt,record)
    print(receipt)


def advance(folder, plan, record, observed_path, reconcile, retry):
    receipt=folder/'receipt.json'
    if record['cursor']>=len(plan['actions']):
        print(receipt)
        return
    index=record['cursor'];action=plan['actions'][index];step=record['steps'][index]
    pending=step.get('phase')=='awaiting-provider'
    require_equal(reconcile,pending,'Use reconcile only for a pending host attempt; pending readers never dispatch')
    if pending:
        require_items(observed_path,'Read authoritative state to reconcile the pending host attempt')
        reconcile_provider(plan,record,receipt,observed_path,retry)
        return
    require_equal(record['status'] in {'ready','blocked','local-intent'},True,'Receipt phase refuses execution')
    if action['kind']=='host':
        require_items(observed_path,'Read authoritative before-state before host dispatch')
        host_action(action)
        value=load(observed_path)
        object_fields(value,{'provider':str,'id':str,'origin':str,'observed_at':str,'source':str,'state':dict})
        require_equal((value['provider'],value['id'],value['origin']),(action['provider'],action['id'],'live'),'Need matching authoritative live observation')
        nonempty_text(value['source'],1048576)
        timestamp=datetime.fromisoformat(value['observed_at'])
        if timestamp.tzinfo is None or not -30<=(datetime.now(timezone.utc)-timestamp).total_seconds()<=300:
            raise ValueError('Observation stale, naive or implausibly future-dated; reread provider')
        require_equal(digest(value['state']),digest(action['before']),'Host before-state differs from approved plan')
        step.update(phase='awaiting-provider',attempt=uuid.uuid4().hex)
        record.update(status='awaiting-provider',pending=index)
        store_observation(record,receipt,dict(value,attempt=step['attempt']))
        save(receipt,record)
        print(json.dumps(dict(dispatch_granted=True,attempt=step['attempt'],action=action,scope='ONLY this successful uninterrupted invocation; one call. Resumed/readers observation-only.')))
        return
    record.update(status='local-intent',pending=index)
    save(receipt,record)
    (backup_skill if action['kind'] in {'skill_backup','archive'} else publish_file)(action,step,record,receipt)
    append_unique(record['completed'],index)
    record.update(cursor=index+1,pending=None,status='complete' if index+1==len(plan['actions']) else 'ready')
    record.pop('error',None)
    record['skipped']=[]
    save(receipt,record)
    print(receipt)


def open_receipt(args, folder, plan):
    receipt=folder/'receipt.json'
    if receipt.exists():
        record=load_receipt(receipt)
    else:
        nonempty_text(args.approval_ref,2000)
        record={
            'format':plan['format'],
            'plan_hash':digest(plan),
            'project':plan['project'],
            'approval_ref':args.approval_ref,
            'status':'ready',
            'cursor':0,
            'steps':[{} for a in plan['actions']],
            'observations':[],
            'observation_storage':'files-v1',
            'observation_head':None,
            'observation_count':0,
            'completed':[],
            'pending':None,
            'skipped':[],
            'preflight_complete':False}
    require_equal((record.get('format'),record.get('plan_hash')),(plan['format'],digest(plan)),'Existing receipt differs from immutable plan')
    if args.command!='undo' and (record['status']=='restored' or record.get('direction')=='undo'):
        raise ValueError('Undo started; new cleanup needs a fresh audit')
    for action in plan['actions']:
        if action['kind']=='host':
            host_action(action)
    migrate_observations(record,receipt)
    save(folder/'fence.json',{'receipt':str(receipt)})
    return record


def execute(args, folder):
    plan=load(folder/'plan.json');receipt=folder/'receipt.json'
    require_equal(args.confirm,digest(plan),'Exact plan confirmation required')
    reject_overlaps(plan['actions'])
    local=[a for a in plan['actions'] if a['kind']!='host']
    targets=[plan['project'],*action_targets(plan['actions'],dependencies=True)]
    with mutation_scope(receipt,targets):
        fence(folder,receipt)
        record=open_receipt(args,folder,plan)
        try:
            if not record.get('preflight_complete') and args.command!='undo':
                for action in local:
                    check_operation(action,Path(plan['project']))
                record['preflight_complete']=True
                save(receipt,record)
            if args.command=='undo':
                undo_plan(plan,record,receipt,args.approval_ref)
            else:
                advance(folder,plan,record,args.observed,args.command=='reconcile',args.retry_decision_ref)
        except (OSError,ValueError) as exc:
            record.update(status='blocked',error=str(exc),skipped=list(range(record['cursor']+1,len(plan['actions']))))
            save(receipt,record)
            raise


def undo_plan(plan, record, receipt, approval):
    nonempty_text(approval,1048576)
    started=set(record['completed'])
    started.update(i for i,step in enumerate(record['steps']) if step)
    if any(plan['actions'][i]['kind']=='host' for i in started):
        raise ValueError('Host recovery needs supported same-provider controls and independent verification; local undo held')
    record.update(undo_approval_ref=approval,direction='undo',status='restoring')
    save(receipt,record)
    for index in sorted(started,reverse=True):
        action=plan['actions'][index]
        if action['kind'] in {'skill_backup','archive'}:
            backup_skill(action,record['steps'][index],record,receipt,undo=True)
            state=backup_state(action)
            expect_state(state,dict(source='match',backup='absent'))
        else:
            undo_file(action,record['steps'][index],record,receipt)
            state=file_state(action,record['steps'][index])
            expect_state(state,FILE_RESTORED[action['kind']])
        require_equal(record['steps'][index].get('undone'),True,'Started local step remains unresolved; terminal undo refused')
        record['steps'][index].update(undo_observed=state,undo_observed_at=now())
        save(receipt,record)
    record['undo_observation']='Every started local step observed restored; untouched future steps were not executed'
    record.update(status='restored',pending=None)
    save(receipt,record)
    print(receipt)


def main():
    parser=argparse.ArgumentParser(description=__doc__)
    commands=parser.add_subparsers(dest='command',required=True)
    for name,handler in {'preview':preview,'next':execute,'reconcile':execute,'undo':execute}.items():
        command=commands.add_parser(name)
        command.set_defaults(handler=handler)
        command.add_argument('--run',required=True)
        if name=='preview':
            command.add_argument('--spec',type=Path,required=True)
        else:
            command.add_argument('--confirm',required=True)
            command.add_argument('--approval-ref')
            command.add_argument('--observed',type=Path)
            command.add_argument('--retry-decision-ref')
    args=parser.parse_args()
    args.handler(args,run_path(args.run))


if __name__=='__main__':
    try:
        main()
    except (OSError,ValueError,TypeError,KeyError,UnicodeError) as exc:
        sys.exit(f'Workflow stopped: {exc}')
