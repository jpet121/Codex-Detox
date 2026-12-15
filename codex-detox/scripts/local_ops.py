"""Capture, compare, publish and restore user-owned local changes exclusively."""
import hashlib
import json
from pathlib import Path

from core import PERSONAL, guarded, read_bytes, exclusive_move, write_exclusive, save, file_identity, object_fields, require_equal, require_items, require_bound, nonempty_text, observe_paths, expect_state, state_is, now
from inventory import bundle, ownership
from journal import validate_location, ARCHIVE_MODES, observed as backup_state

move = exclusive_move

FILE_INITIAL={'edit':dict(original='match'),'create':dict(original='absent')}
FILE_PUBLISHED={'edit':dict(published='match',captured='match'),'create':dict(published='match')}
FILE_RESTORED={'edit':dict(original='match',captured='absent'),'create':dict(original='absent')}
FILE_UNDO_READY={'edit':dict(original='absent',captured='match'),'create':dict(original='absent')}


def scope_file(source, project):
    source = guarded(source)
    if not source.is_relative_to(project) or source==project or '.git' in source.relative_to(project).parts:
        raise ValueError('File target must be inside the selected project, outside Git metadata')
    if not source.parent.is_dir():
        raise ValueError('Create parent must already exist and be inspected')
    return source


def prepare_local(spec, project, folder, index):
    kind=spec['kind']
    fields={'confirmed_scope':str,'dependency_reviewed':bool,'evidence':list} if kind=='skill_backup' else {'proposed_file':str}
    object_fields(spec,'kind source reason',**fields)
    source=guarded(Path(spec['source']))
    action=dict(kind=kind,source=str(source),reason=spec['reason'],recovery=str(source.parent/f'.codex-detox-recovery-{folder.name}-{index}'))
    if kind=='skill_backup':
        require_equal(source.parent in {project/'.agents/skills',PERSONAL},True,'Backup requires standard user-owned scope')
        require_equal(source.name=='codex-detox',False,'The executing kit stays protected')
        require_equal(spec['confirmed_scope'],str(source.parent),'Confirm the exact skill parent scope')
        require_equal(spec['dependency_reviewed'],True,'Review skill dependencies before backup')
        require_items(spec['evidence'])
        for item in spec['evidence']:
            nonempty_text(item,1048576)
        reason=ownership(source)[0]
        require_equal(reason,'',reason)
        inspected=bundle(source)
        require_equal(inspected['name']=='codex-detox',False,'The executing kit cannot back itself up')
        action.update(fingerprint=inspected['fingerprint'],evidence=spec['evidence'])
    else:
        scope_file(source,project)
        before=original=None
        if kind=='edit':
            before=file_identity(source)
            original=read_bytes(source)
            require_equal(hashlib.sha256(original).hexdigest(),before['sha256'],'Original changed during preview')
        else:
            require_equal(source.exists(),False,'Create target is occupied')
        proposed=read_bytes(Path(spec['proposed_file']))
        action.update(before=before,original_hex=original.hex() if original is not None else None,proposed_hex=proposed.hex())
    require_bound(len(json.dumps(action,ensure_ascii=False,indent=2).encode('utf-8')),1048576,'File snapshot exceeds private plan bound; handle manually')
    return action


def file_state(action, step):
    source,recovery=Path(action['source']),Path(action['recovery'])
    before,proposed=action['before'],step.get('proposed_identity')
    return observe_paths({
        'original':(source,before),
        'published':(source,proposed),
        'captured':(recovery/'captured',before),
        'proposed':(recovery/'proposed',proposed),
        'undo-published':(recovery/'undo-published',proposed)},file_identity)


def check_operation(action, project):
    source=guarded(Path(action['source']))
    if action['kind']=='archive':
        validate_location({k:action[k] for k in ['source','backup','keep','fingerprint']},project,action['run'],False)
        expect_state(backup_state(action),dict(source='match',backup='absent',keep='match'))
        return
    require_equal(guarded(Path(action['recovery'])).exists(),False,'Recovery destination is occupied before first execution')
    if action['kind']=='skill_backup':
        require_equal(source.parent in {project/'.agents/skills',PERSONAL} and source.name!='codex-detox',True,'Backup scope changed')
        require_equal(ownership(source)[0],'','Skill ownership changed')
        expect_state(backup_state(action),dict(source='match',backup='absent'))
        return
    scope_file(source,project)
    expect_state(file_state(action,{}),FILE_INITIAL[action['kind']])


def move_step(step, phase, record, receipt, source, target):
    step['phase']=phase
    save(receipt,record)
    move(source,target)


def publish_file(action, step, record, receipt):
    source,recovery=Path(action['source']),Path(action['recovery'])
    captured,proposed,snapshot=recovery/'captured',recovery/'proposed',recovery/'snapshot'
    kind=action['kind']
    if not step:
        check_operation(action,Path(record['project']))
        recovery.mkdir(mode=0o700)
        if kind=='edit':
            write_exclusive(snapshot,bytes.fromhex(action['original_hex']),action['before']['mode'])
        mode=action['before']['mode'] if action['before'] else 0o600
        write_exclusive(proposed,bytes.fromhex(action['proposed_hex']),mode)
        step.update(phase='prepared',proposed_identity=file_identity(proposed))
        save(receipt,record)
    state=file_state(action,step)
    if state['published']=='match':
        expect_state(state,FILE_PUBLISHED[kind])
        step['phase']='done'
        save(receipt,record)
        return
    if kind=='edit':
        if state['captured']=='absent':
            expect_state(state,dict(original='match'))
            move_step(step,'capturing',record,receipt,source,captured)
        state=file_state(action,step)
        if state['captured']!='match':
            record['phase']='conflict'
            save(receipt,record)
            move(captured,source)
            raise ValueError('Concurrent change preserved; stale proposal was not published. Inspect recovery paths.')
    expect_state(state,dict(published='absent',proposed='match'))
    move_step(step,'publishing',record,receipt,proposed,source)
    expect_state(file_state(action,step),FILE_PUBLISHED[kind])
    step['phase']='done'
    save(receipt,record)


def backup_skill(action, step, record, receipt, undo=False):
    if not step:
        check_operation(action,Path(record['project']))
    source=Path(action['source'])
    backup=Path(action.get('backup',action.get('recovery')))
    if action['kind']=='archive':
        raw={k:action[k] for k in ['source','backup','keep','fingerprint']}
        validate_location(raw,Path(record['project']),action['run'],undo)
        if not undo:
            expect_state(backup_state(action),dict(keep='match'))
    states={
        False:dict(source='absent',backup='match'),
        True:dict(source='match',backup='absent')}
    state=backup_state(action)
    if step.get('undone'):
        expect_state(state,states[True])
    if not state_is(state,states[undo]):
        expect_state(state,states[not undo])
        if not undo:
            require_equal(step.get('phase')=='done',False,'Skill manually restored; reconcile before reapplying')
            require_equal(ownership(source)[0],'','Skill ownership changed')
        mode=ARCHIVE_MODES[undo]
        paths={'source':source,'backup':backup}
        src,dst=paths[mode['source']],paths[mode['target']]
        guarded(dst.parent).mkdir(parents=True,exist_ok=True,mode=0o700)
        move_step(step,mode['phase'],record,receipt,src,dst)
    state=backup_state(action)
    expect_state(state,states[undo])
    step.update(phase='done',undone=undo,observed=state,observed_at=now())
    save(receipt,record)




def undo_file(action, step, record, receipt):
    source,recovery=Path(action['source']),Path(action['recovery'])
    scope_file(source,Path(record['project']))
    captured,published=recovery/'captured',recovery/'undo-published'
    kind=action['kind']
    state=file_state(action,step)
    if step.get('undone'):
        expect_state(state,FILE_RESTORED[kind])
        return
    if kind=='edit' and state_is(state,FILE_RESTORED[kind]):
        step['undone']=True
        save(receipt,record)
        return
    if state['published']=='match':
        move_step(step,'undo-capturing',record,receipt,source,published)
    state=file_state(action,step)
    if state['undo-published']=='changed':
        record['phase']='conflict'
        save(receipt,record)
        move(published,source)
        raise ValueError('Changed publication preserved; inspect recovery paths before continuing undo')
    require_items('match' in (state['proposed'],state['undo-published']),'Missing or changed recovery proposal; preserve all versions')
    expect_state(state,FILE_UNDO_READY[kind])
    if kind=='edit':
        move_step(step,'undo-restoring-captured',record,receipt,captured,source)
    state=file_state(action,step)
    expect_state(state,FILE_RESTORED[kind])
    step.update(undone=True,undo_observed=state,undo_observed_at=now())
    save(receipt,record)
