"""Archive compatibility and observation-based recovery, with exclusive moves."""
import os
import stat
import sys
from pathlib import Path

from core import PERSONAL, digest, guarded, read_bytes, save, load_receipt, exclusive_move, mutation_scope, fence, action_targets, reject_overlaps, append_unique, observe_paths, require_equal, require_items, format_state
from inventory import bundle, ownership, git_checked, ancestry

# Public compatibility seam retained for original process-exit/failure assertions.
safe_rename = exclusive_move
ARCHIVE_MODES={
    False:dict(stride=1,direction='apply',running='applying',finished='applied',phase='moving',source='source',target='backup'),
    True:dict(stride=-1,direction='undo',running='restoring',finished='restored',phase='undo-moving',source='backup',target='source')}


def observed(action, legacy=False):
    if not legacy:
        paths={name:(Path(action[name]),action['fingerprint']) for name in ['source','backup','keep']}
        return observe_paths(paths,bundle,field='fingerprint')
    result={}
    for role in ['source','backup','keep']:
        try:
            path=guarded(Path(action[role]))
            if not path.exists():
                result[role]='absent'
                continue
            require_equal(set(path.iterdir()),{path/'SKILL.md'},'Legacy receipt only supports a single SKILL.md')
            file=path/'SKILL.md'
            fingerprint=digest([read_bytes(file).hex(),stat.S_IMODE(file.stat().st_mode)])
            result[role]='match' if fingerprint==action['fingerprint'] else 'changed'
        except (ValueError,OSError,UnicodeError) as exc:
            result[role]=f'unverified: {exc}'
    return result


def validate_location(action, project, run, undo):
    require_equal(set(action),{'source','backup','keep','fingerprint'},'Invalid archive action fields')
    source,backup,keep=[guarded(Path(action[k])) for k in ['source','backup','keep']]
    require_equal((source.parent,keep.parent),(project/'.agents/skills',PERSONAL),'Archive source/retained scope invalid')
    require_equal(source==keep,False,'Archive source must differ from retained bundle')
    require_equal(source.name=='codex-detox',False,'Executing kit stays protected')
    reason,metadata=ownership(source)
    if not undo:
        require_equal(reason,'',reason)
    if undo and metadata is None:
        root=ancestry(project)[0]
        if (root/'.git').exists():
            metadata=guarded(Path(os.fsdecode(git_checked(root,'rev-parse','--absolute-git-dir').stdout.rstrip(b'\r\n'))))
    base=metadata/'codex-detox-backups' if metadata else project/'.codex-detox-backups'
    require_equal(backup,base/run/source.name,'Archive backup location no longer matches scope')


def settle_move(record, key, action, legacy):
    state=observed(action,legacy)
    location={('match','absent'):'source',('absent','match'):'backup'}.get((state['source'],state['backup']),'ambiguous')
    pending=record.get('pending',{})
    if pending.get('id')==key:
        require_items(location in {'source','backup'},f'Interrupted move unresolved: {state}')
        direction=pending['direction']
        completed_at={'apply':'backup','undo':'source'}
        if location==completed_at[direction]:
            append_unique(record[{'apply':'completed','undo':'restored'}[direction]],key)
        record.pop('pending')
    if legacy and location=='backup':
        append_unique(record['completed'],key)
    return state,location


def reconcile_item(record, key, action, observation, undo):
    state,location=observation
    if undo:
        if key not in record['completed']:
            return False
        if key in record['restored']:
            require_equal(location,'source',f'Restored path later changed: {state}')
            return False
        if location=='source':
            append_unique(record.setdefault('already_restored',[]),key)
            append_unique(record['restored'],key)
    expected='source'
    if key in record['completed']:
        expected='backup'
    if key in record['restored']:
        expected='source'
    require_equal(location,expected,f'Path state differs: {action["source"]}: {format_state(state)}')
    if not undo:
        require_equal(state['keep'],'match','Retained bundle changed or unavailable')
    return {'apply':expected=='source','undo':expected=='backup'}[record['direction']]


def archive(folder, audit, ids, token, undo=False, binding=None):
    path=folder/'receipt.json'
    project=guarded(Path(audit['project']))
    actions=audit['actions']
    reject_overlaps([actions[k] for k in ids])
    legacy=audit.get('version',1)==1
    require_equal((project/'.codex-detox.lock').exists(),False,'Earlier operation lock present; inspect its owner before recovery')
    require_equal((legacy,undo)==(True,False),False,'Legacy records support recovery only')
    record=load_receipt(path) if path.exists() else dict(
        ids=ids,
        plan=[actions[k] for k in ids],
        confirmation=token,
        completed=[],
        restored=[],
        approval_ref='Explicit caller invocation with exact --confirm; not independent proof of user authority')
    if binding is not None:
        record['review_binding']=binding
    require_equal((record.get('ids'),record.get('confirmation')),(ids,token),'Existing receipt belongs to another plan')
    require_equal(record.get('format')=='codex-detox-plan-v3',False,'Existing receipt belongs to a mixed plan')
    if not undo:
        require_equal(record.get('direction')=='undo',False,'Undo started; new cleanup needs a fresh audit')
    targets=[project,*action_targets([actions[k] for k in ids],dependencies=True)]
    with mutation_scope(path,targets):
        fence(folder,path)
        perform_archive(folder,audit,ids,record,undo,legacy)


def perform_archive(folder, audit, ids, record, undo, legacy):
    path,project=folder/'receipt.json',Path(audit['project'])
    mode=ARCHIVE_MODES[undo]
    ordered=ids[::mode['stride']]
    record.update(direction=mode['direction'],status=mode['running'])
    try:
        for key in ordered:
            action=audit['actions'][key]
            validate_location(action,project,folder.name,undo)
            reconcile_item(record,key,action,settle_move(record,key,action,legacy),undo)
        save(path,record)
        for key in ordered:
            action=audit['actions'][key]
            validate_location(action,project,folder.name,undo)
            if not reconcile_item(record,key,action,settle_move(record,key,action,legacy),undo):
                continue
            src,dst=Path(action[mode['source']]),Path(action[mode['target']])
            guarded(dst.parent).mkdir(parents=True,exist_ok=True,mode=0o700)
            record['pending']={'id':key,'direction':record['direction']}
            save(path,record)
            safe_rename(src,dst)
            reconcile_item(record,key,action,settle_move(record,key,action,legacy),undo)
            save(path,record)
        record['status']=mode['finished']
    except (ValueError,OSError) as exc:
        pending=record.get('pending')
        if pending:
            try:
                settle_move(record,pending['id'],audit['actions'][pending['id']],legacy)
            except (ValueError,OSError):
                pass  # Preserve unresolved intent; never infer an unobserved move outcome.
        record.update(status='blocked',error=str(exc))
        raise
    finally:
        record['observed']={k:observed(audit['actions'][k],legacy) for k in ids}
        save(path,record)
        print(path)
        print('Status: '+record['status'],file=sys.stderr)
        print('\n'.join(map(format_state,record['observed'].values())),file=sys.stderr)
