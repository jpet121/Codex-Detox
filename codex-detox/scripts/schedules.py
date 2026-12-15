"""Compatibility pause/resume ledger; Codex performs the actual provider call."""
import argparse
import json
import sys
from pathlib import Path

sys.dont_write_bytecode=True
from core import run_path, load, load_receipt, save, digest, mutation_scope, fence, now, object_fields, nonempty_text
from observations import store_observation, migrate_observations


def transition(args, folder, value, plan):
    receipt=folder/('schedule-'+digest(value['id'])+'.json')
    project=load(folder/'audit.json')['project']
    with mutation_scope(receipt,[project,('legacy-schedule',value['id'])]):
        fence(folder,receipt)
        record=load_receipt(receipt) if receipt.exists() else dict(plan=plan,status='new',observations=[],observation_storage='files-v1',observation_head=None,observation_count=0,confirmation=digest(plan))
        if record['plan']!=plan:
            raise ValueError('Schedule differs from bound plan')
        migrate_observations(record,receipt)
        operation=args.operation
        allowed,expected,target={
            'prepare':({'new'},True,'pause-pending'),
            'verify':({'pause-pending','paused'},False,'paused'),
            'prepare-undo':({'paused'},False,'resume-pending'),
            'verify-undo':({'resume-pending','resumed'},True,'resumed')}[operation]
        valid=record['status'] in allowed and value['enabled'] is expected
        store_observation(record,receipt,dict(observed_at=now(),operation=operation,state=value,matched=valid,authority='caller-supplied; agent must retain actual fresh same-provider response'))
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
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('operation',choices=['preview','prepare','verify','prepare-undo','verify-undo'])
    parser.add_argument('--run',required=True)
    parser.add_argument('--observed',type=Path,required=True)
    parser.add_argument('--confirm')
    args=parser.parse_args();folder=run_path(args.run)
    value=load(args.observed)
    object_fields(value,{'id':str,'title':str,'enabled':bool})
    nonempty_text(value['id'],1048576)
    nonempty_text(value['title'],1048576)
    plan=dict(run=args.run,id=value['id'],title=value['title'],before=True,after=False)
    if args.operation=='preview':
        if not value['enabled']:
            raise ValueError('Task already paused')
        print(json.dumps(plan,indent=2))
        print('Confirmation:',digest(plan))
        return
    if args.confirm!=digest(plan):
        raise ValueError('Wrong token or changed task identity/title')
    transition(args,folder,value,plan)


if __name__=='__main__':
    try:
        main()
    except (OSError,ValueError,TypeError,KeyError) as exc:
        sys.exit(f'Schedule stopped: {exc}')
