"""Archive approved copies and reconcile exclusive moves from observations."""
import os
import sys
from pathlib import Path

from core import expect_state, digest, load, RECORD_LIMIT, record_bytes, require_bound, PERSONAL, guarded, save, load_receipt, exclusive_move, mutation_scope, fence, action_targets, reject_overlaps, observe_paths, require_equal, require_items, format_state
from inventory import protected_skill, archive_destination, recovery_folder, bundle, ownership, git_checked, ancestry

# Public compatibility seam retained for original process-exit/failure assertions.
safe_rename = exclusive_move
ARCHIVE_MODES={
    False:dict(stride=1,direction='apply',running='applying',finished='applied',phase='moving',source='source',target='backup'),
    True:dict(stride=-1,direction='undo',running='restoring',finished='restored',phase='undo-moving',source='backup',target='source')}


def observed(action, legacy=False):
    if not legacy:
        paths={name:(Path(action.get(name,action.get('recovery'))),action['fingerprint']) for name in ['source','backup']}
        if action.get('kind')!='skill_backup':
            paths['keep']=(Path(action['keep']),action['fingerprint'])
        return observe_paths(paths,bundle,field='fingerprint')
    paths={name:(Path(action[name]),action['fingerprint']) for name in ['source','backup','keep']}
    return observe_paths(paths,bundle,field='fingerprint',legacy=True)


def validate_location(action, project, run, undo):
    require_equal(set(action),{'source','backup','keep','fingerprint'},'Invalid archive action fields')
    source,backup,keep=[guarded(action[k]) for k in ['source','backup','keep']]
    require_equal((source.parent,keep.parent),(project/'.agents/skills',PERSONAL),'Archive source/retained scope invalid')
    require_equal(source==keep,False,'Archive source must differ from retained bundle')
    if not undo:
        current = source if source.exists() else backup
        if protected_skill(source, bundle(current)['name']) or recovery_folder(keep):
            raise ValueError('Executing kit and recovery folders stay protected')
    reason,metadata=ownership(source)
    if not undo:
        require_equal(reason,'',reason)
    if undo and metadata is None:
        root=ancestry(project)[0]
        if (root/'.git').exists():
            metadata=guarded(os.fsdecode(git_checked(root,'rev-parse','--absolute-git-dir').stdout.rstrip(b'\r\n')))
    require_equal(backup,archive_destination(project, metadata, run, source),'Archive backup location no longer matches scope')


def validate_skill_move(action, project, run, undo, legacy=False):
    # Check again after durable intent. An unrelated writer can still race
    # the exclusive rename, so callers also verify the post-move state.
    archive = action.get('kind') != 'skill_backup'
    if archive:
        validate_location(action, project, run, undo)
    if not archive or undo:
        require_equal(ownership(Path(action['source']))[0], '', 'Skill ownership changed')
    mode = ARCHIVE_MODES[undo]
    expected = {mode['source']:'match', mode['target']:'absent'}
    if archive and not undo:
        expected['keep'] = 'match'
    expect_state(observed(action,legacy),expected)


class ArchiveHistory:
    """Index the receipt lists in memory without changing their serialized order."""
    def __init__(self, record):
        self.record = record
        self.seen = {name:set(record.get(name, ()))
                     for name in ('completed', 'restored', 'already_restored')}

    def add(self, name, key):
        if key not in self.seen[name]:
            self.record.setdefault(name, []).append(key)
            self.seen[name].add(key)


def settle_move(history, key, action, legacy):
    record=history.record
    state=observed(action,legacy)
    location={('match','absent'):'source',('absent','match'):'backup'}.get((state['source'],state['backup']),'ambiguous')
    pending=record.get('pending',{})
    if pending.get('id')==key:
        require_items(location in {'source','backup'},f'Interrupted move unresolved: {state}')
        direction=pending['direction']
        completed_at={'apply':'backup','undo':'source'}
        if location==completed_at[direction]:
            history.add({'apply':'completed','undo':'restored'}[direction],key)
        record.pop('pending')
    if legacy and location=='backup':
        history.add('completed',key)
    return state,location


def reconcile_item(history, key, action, observation, undo):
    state,location=observation
    if undo:
        if key not in history.seen['completed']:
            return False
        if key in history.seen['restored']:
            require_equal(location,'source',f'Restored path later changed: {state}')
            return False
        if location=='source':
            history.add('already_restored',key)
            history.add('restored',key)
    expected='source'
    if key in history.seen['completed']:
        expected='backup'
    if key in history.seen['restored']:
        expected='source'
    require_equal(location,expected,f'Path state differs: {action["source"]}: {format_state(state)}')
    if not undo:
        require_equal(state['keep'],'match','Retained bundle changed or unavailable')
    return {'apply':expected=='source','undo':expected=='backup'}[history.record['direction']]


def new_receipt(actions, ids, token, binding):
    record = dict(
        ids=ids,
        plan=[actions[k] for k in ids],
        confirmation=token,
        completed=[],
        restored=[],
        approval_ref='Explicit caller invocation with exact --confirm; not independent proof of user authority')
    if binding is not None:
        record['review_binding']=binding
    # Budget the most populated normal undo state before promising a token.
    # Include every ID in both normal and already-restored lists and keep
    # headroom for a pending move, current path states and a diagnostic.
    if ids:
        peak = dict(record, direction='apply', status='restoring', completed=ids,
                    restored=ids, already_restored=ids,
                    pending=dict(direction='apply', id=max(ids, key=len)),
                    observed={key:dict(source='absent', backup='absent', keep='changed') for key in ids},
                    error='x'*2048)
        require_bound(len(record_bytes(peak)), RECORD_LIMIT,
                      'Archive receipt would exceed 1 MiB. Split the work before approval')
    return record


def archive(folder, audit, ids, token, undo=False, binding=None):
    path=folder/'receipt.json'
    project=guarded(audit['project'])
    actions=audit['actions']
    reject_overlaps([actions[k] for k in ids])
    legacy=audit.get('version',1)==1
    require_equal((project/'.codex-detox.lock').exists(),False,'Earlier operation lock present; inspect its owner before recovery')
    require_equal((legacy,undo)==(True,False),False,'Legacy records support recovery only')
    record=load_receipt(path) if path.exists() else new_receipt(actions, ids, token, binding)
    require_equal((record.get('ids'),record.get('confirmation')),(ids,token),'Existing receipt belongs to another plan')
    require_equal(record.get('format') in ('codex-detox-plan-v3','codex-detox-plan-v4'),False,'Existing receipt belongs to a mixed plan')
    if not undo:
        require_equal(record.get('direction')=='undo',False,'Undo started; new cleanup needs a fresh audit')
    targets=[project,*action_targets([actions[k] for k in ids],dependencies=True)]
    with mutation_scope(path,targets) as reserve:
        fence(folder,path)
        if not path.exists():
            record.update(status='ready')
            save(path,record,overwrite=False)
        reserve()
        perform_archive(folder,audit,ids,record,undo,legacy)


def replay_cursor(path, record):
    """Expand the durable ordered prefix for status, recovery and undo."""
    marker=record.pop('archive_cursor')
    progress=load(path.with_name('archive-progress.json'))
    require_equal((marker,progress['base']),(digest(record),marker),'Archive checkpoint mismatch')
    undo=record['direction']=='undo'
    ordered=record['ids'][::ARCHIVE_MODES[undo]['stride']]
    count=progress['count']
    pending=progress['pending']
    require_items(type(count) is int and type(pending) is bool and
                  0<=count<=len(ordered)-int(pending),'Invalid archive progress')
    completed=set(record['completed'])
    target=record['restored' if undo else 'completed']
    seen=set(target)
    for key in ordered[:count]:
        if key not in seen and (not undo or key in completed):
            target.append(key)
            seen.add(key)
    if pending:
        record['pending']=dict(id=ordered[count],direction=record['direction'])


def perform_archive(folder, audit, ids, record, undo, legacy):
    path,project=folder/'receipt.json',Path(audit['project'])
    mode=ARCHIVE_MODES[undo]
    ordered=ids[::mode['stride']]
    history=ArchiveHistory(record)
    final_states=None
    record.update(direction=mode['direction'],status=mode['running'])
    try:
        for key in ordered:
            action=audit['actions'][key]
            validate_location(action,project,folder.name,undo)
            reconcile_item(history,key,action,settle_move(history,key,action,legacy),undo)
        # Detach any previous cursor before reusing its slot. The full
        # checkpoint stays immutable while each move advances a small prefix.
        save(path,record)
        cursor=folder/'archive-progress.json'
        base=digest(record)
        save(cursor,dict(base=base,count=0,pending=False))
        save(path,dict(record,archive_cursor=base))
        for index,key in enumerate(ordered):
            action=audit['actions'][key]
            validate_location(action,project,folder.name,undo)
            if not reconcile_item(history,key,action,settle_move(history,key,action,legacy),undo):
                continue
            src,dst=Path(action[mode['source']]),Path(action[mode['target']])
            guarded(dst.parent).mkdir(parents=True,exist_ok=True,mode=0o700)
            record['pending']={'id':key,'direction':record['direction']}
            save(cursor,dict(base=base,count=index,pending=True))
            validate_skill_move(action,project,folder.name,undo,legacy)
            safe_rename(src,dst)
            reconcile_item(history,key,action,settle_move(history,key,action,legacy),undo)
            save(cursor,dict(base=base,count=index+1,pending=False))
        # Use the same final observations for validation and the saved receipt.
        final_states={k:observed(audit['actions'][k],legacy) for k in ids}
        for key,state in final_states.items():
            if undo and key not in history.seen['completed']:
                continue
            require_equal((state[mode['source']], state[mode['target']]), ('absent','match'),
                          f'Final archive state changed for {key}: {format_state(state)}')
            if not undo:
                require_equal(state['keep'],'match',f'Retained bundle changed for {key}')
        record['status']=mode['finished']
        record.pop('error',None)
    except (ValueError,OSError) as exc:
        pending=record.get('pending')
        if pending:
            try:
                settle_move(history,pending['id'],audit['actions'][pending['id']],legacy)
            except (ValueError,OSError):
                pass  # Preserve unresolved intent; never infer an unobserved move outcome.
        record.update(status='blocked',error=str(exc))
        raise
    finally:
        if final_states is None:
            final_states={k:observed(audit['actions'][k],legacy) for k in ids}
        record['observed']=final_states
        save(path,record)
        print(path)
        print('Status: '+record['status'],file=sys.stderr)
        print('\n'.join(map(format_state,record['observed'].values())),file=sys.stderr)
