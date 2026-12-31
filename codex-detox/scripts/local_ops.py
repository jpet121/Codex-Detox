"""Capture, compare, publish and restore user-owned local changes exclusively."""
import hashlib
import os
from pathlib import Path
from functools import cache

from core import record_bytes, PERSONAL, guarded, read_bytes, exclusive_move, write_exclusive, save, file_identity, object_fields, require_equal, require_items, require_bound, nonempty_text, observe_paths, expect_state, state_is, now
from inventory import git_metadata, recovery_folder, bundle, ownership, protected_skill
from journal import validate_skill_move, validate_location, ARCHIVE_MODES, observed as backup_state

move = exclusive_move

FILE_INITIAL={'edit':dict(original='match'),'create':dict(original='absent')}
FILE_PUBLISHED={'edit':dict(published='match',captured='match'),'create':dict(published='match')}
FILE_RESTORED={'edit':dict(original='match',captured='absent'),'create':dict(original='absent')}
FILE_UNDO_READY={'edit':dict(original='absent',captured='match'),'create':dict(original='absent')}


def scope_file(source, project, *, restoring=False):
    source = guarded(source)
    if not source.is_relative_to(project) or source==project:
        raise ValueError('File target must be inside the selected project, outside Git metadata')
    # Only undo of a previously admitted operation may recover a legacy
    # project rooted inside metadata. Keep all target checks below the root.
    if not restoring and any(git_metadata(p) for p in (project, *project.parents)):
        raise ValueError('Project must be outside Git metadata')
    parent = project
    for part in source.relative_to(project).parts:
        parent = parent/part
        if git_metadata(parent):
            raise ValueError('File target must be outside Git metadata')
    if not source.parent.is_dir():
        raise ValueError('Create parent must already exist and be inspected')
    return source


def eligible_backup(source, project):
    require_equal(recovery_folder(source), False, 'Recovery folders cannot be backed up again')
    require_equal(source.parent in {project/'.agents/skills',PERSONAL},True,'Backup requires standard user-owned scope')
    inspected=bundle(source)
    require_equal(protected_skill(source, inspected['name']),False,'The executing kit cannot back itself up')
    reason=ownership(source)[0]
    require_equal(reason,'',reason)
    return inspected


def prepare_local(spec, project, folder, index):
    kind=spec['kind']
    fields={'confirmed_scope':str,'dependency_reviewed':bool,'evidence':list} if kind=='skill_backup' else {'proposed_file':str}
    object_fields(spec,'kind source reason',**fields)
    if kind in ('edit','create'):
        require_items(Path(spec['source']).is_absolute(),'File source must be absolute')
    source=guarded(spec['source'])
    action=dict(kind=kind,source=str(source),reason=spec['reason'],recovery=str(source.parent/f'.codex-detox-recovery-{folder.name}-{index}'))
    if kind=='skill_backup':
        inspected=eligible_backup(source, project)
        require_equal(spec['confirmed_scope'],str(source.parent),'Confirm the exact skill parent scope')
        require_equal(spec['dependency_reviewed'],True,'Review skill dependencies before backup')
        require_items(spec['evidence'])
        for item in spec['evidence']:
            nonempty_text(item,1048576)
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
        proposed=read_bytes(spec['proposed_file'])
        action.update(before=before,original_hex=original.hex() if original is not None else None,proposed_hex=proposed.hex())
    require_bound(len(record_bytes(action)),1048576,'File snapshot exceeds private plan bound; handle manually')
    return action


def check_directory(recovery, step):
    # Older receipts do not record a directory identity.
    if 'directory' in step:
        info = guarded(recovery).stat()
        require_equal([info.st_dev, info.st_ino], step['directory'],
                      f'Recovery directory changed: {recovery}')


def file_state(action, step):
    check_directory(action['recovery'], step)
    source,recovery=Path(action['source']),Path(action['recovery'])
    before,proposed=action['before'],step.get('proposed_identity')
    # One observation compares the same live identity against both roles.
    @cache
    def read(path):
        try:
            return file_identity(path)
        except (ValueError, OSError) as exc:
            return exc
    def identity(path):
        value = read(path)
        if isinstance(value, Exception):
            raise value
        return value
    return observe_paths({
        'original':(source,before),
        'published':(source,proposed),
        'captured':(recovery/'captured',before),
        'proposed':(recovery/'proposed',proposed),
        'undo-published':(recovery/'undo-published',proposed)},identity)


def archive_fields(action):
    return {k:action[k] for k in ('source','backup','keep','fingerprint')}


def check_operation(action, project):
    source=guarded(action['source'])
    if action['kind']=='archive':
        validate_location(archive_fields(action),project,action['run'],False)
        expect_state(backup_state(action),dict(source='match',backup='absent',keep='match'))
        return
    require_equal(guarded(action['recovery']).exists(),False,'Recovery destination is occupied before first execution')
    if action['kind']=='skill_backup':
        inspected=eligible_backup(source, project)
        require_equal(inspected['fingerprint'],action['fingerprint'],'Skill backup source changed')
        return
    scope_file(source,project)
    expect_state(file_state(action,{}),FILE_INITIAL[action['kind']])


def move_step(step, phase, record, receipt, source, target, *, file=None):
    step['phase']=phase
    save(receipt,record)
    if 'directory' in step:
        check_directory(step['recovery'], step)
    if file is not None:
        state=file_state(file,step)
        kind=file['kind']
        if phase=='capturing':
            expect_state(state,dict(original='match',proposed='match',captured='absent'))
        elif phase=='undo-capturing':
            expect_state(state,FILE_PUBLISHED[kind])
        elif phase=='undo-restoring-captured':
            expect_state(state,FILE_UNDO_READY[kind])
            require_items('match' in (state['proposed'],state['undo-published']),'Missing or changed recovery proposal')
        else:
            expected=dict(published='absent',proposed='match')
            if kind=='edit':
                expected['captured']='match'
            expect_state(state,expected)
    move(source,target)


def prepare_files(action, step, record, receipt, undo=False):
    """Journal intent before mkdir. Never claim an unrecorded directory on retry."""
    recovery = guarded(action['recovery'])
    if not step:
        check_operation(action, Path(record['project']))
        step.update(phase='preparing', recovery=str(recovery))
        save(receipt, record)
    if 'directory' not in step:
        if recovery.exists():
            raise ValueError(f'Unverified preparation directory. Preserve and inspect before retry: {recovery}')
        if undo:
            return
        recovery.mkdir(mode=0o700)
        info = recovery.stat()
        step['directory'] = [info.st_dev, info.st_ino]
        save(receipt, record)
    check_directory(recovery, step)
    files = {}
    if action['kind'] == 'edit':
        files['snapshot'] = bytes.fromhex(action['original_hex'])
    files['proposed'] = bytes.fromhex(action['proposed_hex'])
    if any(child.name not in files for child in recovery.iterdir()):
        raise ValueError(f'Unknown preparation files. Preserve and inspect {recovery}')
    mode = action['before']['mode'] if action['before'] else 0o600
    for name, data in files.items():
        path = guarded(recovery/name)
        if not path.exists():
            if undo:
                continue
            write_exclusive(path, data, mode)
        identity = file_identity(path)
        require_equal(identity['sha256'], hashlib.sha256(data).hexdigest(),
                      f'Incomplete or changed preparation file. Preserve and inspect {path}')
        if name == 'proposed':
            # Windows chmod exposes only the read-only flag.
            mask = 0o200 if os.name == 'nt' else 0o7777
            if not undo:
                require_equal(identity['mode'] & mask, mode & mask,
                              f'Unexpected proposal permissions. Preserve and inspect {path}')
            step['proposed_identity'] = identity
    if not undo:
        step['phase'] = 'prepared'
        save(receipt, record)


def publish_file(action, step, record, receipt):
    source,recovery=Path(action['source']),Path(action['recovery'])
    captured,proposed=recovery/'captured',recovery/'proposed'
    kind=action['kind']
    if step:
        scope_file(source,Path(record['project']))
    if not step or step.get('phase') == 'preparing':
        prepare_files(action, step, record, receipt)
    state=file_state(action,step)
    if state['published']=='match':
        expect_state(state,FILE_PUBLISHED[kind])
        step['phase']='done'
        save(receipt,record)
        return
    if kind=='edit':
        capturing = state['captured']=='absent'
        if capturing:
            expect_state(state,dict(original='match',proposed='match'))
            move_step(step,'capturing',record,receipt,source,captured,file=action)
        state=file_state(action,step)
        if state['captured']!='match':
            record['phase']='conflict'
            save(receipt,record)
            if not capturing:
                raise ValueError(f'Changed capture. Preserve and inspect {captured} and {source}')
            check_directory(recovery, step)
            move(captured,source)
            raise ValueError('Concurrent change preserved; stale proposal was not published. Inspect recovery paths.')
    expect_state(state,dict(published='absent',proposed='match'))
    move_step(step,'publishing',record,receipt,proposed,source,file=action)
    expect_state(file_state(action,step),FILE_PUBLISHED[kind])
    step['phase']='done'
    save(receipt,record)


def backup_skill(action, step, record, receipt, undo=False):
    if not step:
        check_operation(action,Path(record['project']))
    source=Path(action['source'])
    backup=Path(action.get('backup',action.get('recovery')))
    raw=action
    if action['kind']=='archive':
        raw=archive_fields(action)
        validate_location(raw,Path(record['project']),action['run'],undo)
        if not undo:
            expect_state(backup_state(action),dict(keep='match'))
    states={
        False:dict(source='absent',backup='match'),
        True:dict(source='match',backup='absent')}
    state=backup_state(action)
    if step.get('undone'):
        expect_state(state,states[True])
        return
    if not state_is(state,states[undo]):
        expect_state(state,states[not undo])
        if not undo:
            require_equal(step.get('phase')=='done',False,'Skill manually restored; reconcile before reapplying')
            require_equal(protected_skill(source, bundle(source)['name']),False,'The executing kit stays protected')
        require_equal(ownership(source)[0],'','Skill ownership changed')
        mode=ARCHIVE_MODES[undo]
        paths={'source':source,'backup':backup}
        src,dst=paths[mode['source']],paths[mode['target']]
        guarded(dst.parent).mkdir(parents=True,exist_ok=True,mode=0o700)
        step['phase']=mode['phase']
        save(receipt,record)
        validate_skill_move(raw,Path(record['project']),action.get('run'),undo)
        move(src,dst)
    state=backup_state(action)
    expect_state(state,states[undo])
    if not undo and action['kind'] == 'archive':
        expect_state(state, dict(keep='match'))
    if undo:
        step['phase']='done'
        finish_undo(step,record,receipt,state)
        return
    step.update(phase='done',undone=False,observed=state,observed_at=now())
    save(receipt,record)


def finish_undo(step,record,receipt,state):
    step.update(undone=True,undo_observed=state,undo_observed_at=now())
    save(receipt,record)


def undo_file(action, step, record, receipt):
    source,recovery=Path(action['source']),Path(action['recovery'])
    scope_file(source,Path(record['project']),restoring=bool(step))
    captured,published=recovery/'captured',recovery/'undo-published'
    kind=action['kind']
    state=file_state(action,step)
    if step.get('phase') == 'preparing' and not step.get('undone'):
        prepare_files(action, step, record, receipt, undo=True)
        state=file_state(action,step)
        expect_state(state, FILE_RESTORED[kind])
        step['preparation_cancelled']=True
        finish_undo(step,record,receipt,state)
        return
    if step.get('undone'):
        expect_state(state,FILE_RESTORED[kind])
        return
    if kind=='edit' and state_is(state,FILE_RESTORED[kind]):
        finish_undo(step,record,receipt,state)
        return
    capturing = state['published']=='match'
    if capturing:
        expect_state(state,FILE_PUBLISHED[kind])
        move_step(step,'undo-capturing',record,receipt,source,published,file=action)
    state=file_state(action,step)
    if state['undo-published']=='changed':
        record['phase']='conflict'
        save(receipt,record)
        if not capturing:
            raise ValueError(f'Changed undo capture. Preserve and inspect {published} and {source}')
        check_directory(recovery, step)
        move(published,source)
        raise ValueError('Changed publication preserved; inspect recovery paths before continuing undo')
    require_items('match' in (state['proposed'],state['undo-published']),'Missing or changed recovery proposal; preserve all versions')
    expect_state(state,FILE_UNDO_READY[kind])
    if kind=='edit':
        move_step(step,'undo-restoring-captured',record,receipt,captured,source,file=action)
    state=file_state(action,step)
    expect_state(state,FILE_RESTORED[kind])
    finish_undo(step,record,receipt,state)
