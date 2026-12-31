"""Record compatibility pause/resume phases; use Codex for provider calls."""
import json
import sys
from pathlib import Path

sys.dont_write_bytecode=True
from core import file_lock, RECORD_LIMIT, record_bytes, require_bound, command_args, run_path, load, load_receipt, save, digest, mutation_scope, fence, now, object_fields, nonempty_text
from observations import observation_payload, observation_record, store_observation, migrate_observations


def sample(value, operation, matched):
    return dict(observed_at=now(), operation=operation, state=value, matched=matched,
                authority='caller-supplied; agent must retain actual fresh same-provider response')


def check_capacity(plan, receipt, value):
    # Size the largest normal event and receipt, including a history link.
    record = observation_record(plan=plan, status='resume-pending', confirmation=digest(plan))
    record.update(observation_head='0'*32+'.json', observation_count=999999999)
    _, event, updates = observation_payload(record, receipt, sample(dict(value, enabled=False), 'prepare-undo', False))
    record.update(updates)
    for data in (event, record):
        require_bound(len(record_bytes(data)), RECORD_LIMIT, 'Schedule evidence would exceed 1 MiB')


def transition(args, folder, value, plan):
    receipt=folder/('schedule-'+digest(value['id'])+'.json')
    project=load(folder/'audit.json')['project']
    with mutation_scope(receipt,[project,('legacy-schedule',value['id'])]) as reserve:
        fence(folder,receipt)
        record=load_receipt(receipt) if receipt.exists() else observation_record(plan=plan,status='new',confirmation=digest(plan))
        if record['plan']!=plan:
            raise ValueError('Schedule differs from bound plan')
        operation=args.operation
        allowed,expected,target={
            'prepare':({'new'},True,'pause-pending'),
            'verify':({'pause-pending','paused'},False,'paused'),
            'prepare-undo':({'paused'},False,'resume-pending'),
            'verify-undo':({'resume-pending','resumed'},True,'resumed')}[operation]
        valid=record['status'] in allowed and value['enabled'] is expected
        if record['status']=='new':
            if not valid:
                raise ValueError('Initial transition requires an enabled schedule and prepare')
            check_capacity(plan, receipt, value)
        migrate_observations(record,receipt)
        if not receipt.exists():
            save(receipt, record, overwrite=False)
        reserve()
        store_observation(record, receipt, sample(value, operation, valid))
        if valid:
            record['status']=target
        save(receipt,record)
        save(folder/'fence.json',{'receipt':str(receipt)})
        print(receipt)
        if not valid:
            raise ValueError('Unexpected schedule state/phase; observe and reconcile, never replay a pending dispatch')
        if operation in {'prepare','prepare-undo'}:
            print('Dispatch admission ONLY to this successful uninterrupted invocation, one enabled-only call. Readers/resumed actors are observation-only.',file=sys.stderr)


def main():
    args=command_args(__doc__,{'operation':dict(choices=['preview','prepare','verify','prepare-undo','verify-undo']),'--run':dict(required=True),'--observed':dict(type=Path,required=True),'--confirm':{}})
    folder=run_path(args.run)
    value=load(args.observed)
    object_fields(value,'id title', enabled=bool)
    nonempty_text(value['id'],1048576)
    nonempty_text(value['title'],1048576)
    plan=dict(run=args.run,id=value['id'],title=value['title'],before=True,after=False)
    if args.operation=='preview':
        if not value['enabled']:
            raise ValueError('Task already paused')
        check_capacity(plan, folder/('schedule-'+digest(value['id'])+'.json'), value)
        print(json.dumps(plan,indent=2))
        print('Confirmation:',digest(plan))
        return
    if args.confirm!=digest(plan):
        raise ValueError('Wrong token or changed task identity/title')
    with file_lock(folder):
        transition(args,folder,value,plan)



if __name__=='__main__':
    try:
        main()
    except (OSError,ValueError,TypeError,KeyError) as exc:
        sys.exit(f'Schedule stopped: {exc}')
