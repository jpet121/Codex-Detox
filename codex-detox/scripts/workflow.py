"""Coordinate local helpers and supported host calls through one ordered receipt."""

import json
import re
import sys
import uuid
from datetime import datetime, timezone
from pathlib import Path

sys.dont_write_bytecode = True
from core import (
    file_lock,
    record_bytes,
    command_args,
    guarded,
    run_path,
    load,
    load_receipt,
    save,
    digest,
    mutation_scope,
    fence,
    object_fields,
    require_equal,
    require_items,
    require_bound,
    nonempty_text,
    bounded_text,
    action_targets,
    reject_overlaps,
    append_unique,
    expect_state,
    now,
)
from local_ops import (
    prepare_local,
    check_operation,
    publish_file,
    backup_skill,
    undo_file,
    backup_state,
    file_state,
    FILE_PUBLISHED,
    FILE_RESTORED,
)
from journal import validate_location
from progress import Progress
from brief import load_findings
from observations import observation_record, store_observation, migrate_observations


def host_action(spec):
    object_fields(spec, 'kind provider id control reason recovery', before=dict, after=dict)
    for key in spec.keys() - {'before', 'after'}:
        nonempty_text(spec[key], 1048576)
    require_items(spec['before'])
    require_items(spec['after'])
    if set(spec['after']) - set(spec['before']):
        raise ValueError('Host after-state changes an unbound field')
    if digest(spec['before']) == digest({**spec['before'], **spec['after']}):
        raise ValueError(
            'Host patch must change state. Preserve any legacy pending attempt for manual reconciliation'
        )
    if len(json.dumps(spec)) > 100000:
        raise ValueError('Host plan exceeds bound')
    return spec


def snapshot_path(folder, token):
    require_items(
        isinstance(token, str) and re.fullmatch('[a-f0-9]{64}', token), 'Invalid snapshot pointer'
    )
    return guarded(folder / 'plan-snapshots' / (token + '.json'))


def manifest(plan):
    """Keep small payloads inline. Bind large file bodies by digest and action position."""
    actions = []
    snapshots = {}
    for original in plan['actions']:
        action = original.copy()
        if (
            len(plan['actions']) > 1
            and action['kind'] in ('edit', 'create')
            and (len(action['original_hex'] or '') + len(action['proposed_hex']) >= 4096)
        ):
            data = {key: action.pop(key) for key in ('original_hex', 'proposed_hex')}
            token = digest(data)
            snapshots[token] = data
            action['snapshot_hash'] = token
        actions.append(action)
    if snapshots:
        plan = dict(plan, format='codex-detox-plan-v4', actions=actions)
    return plan, snapshots


def expanded(folder, action):
    if 'snapshot_hash' not in action:
        return action
    token = action['snapshot_hash']
    data = load(snapshot_path(folder, token))
    require_equal(digest(data), token, 'Plan snapshot changed')
    return dict(action, original_hex=data['original_hex'], proposed_hex=data['proposed_hex'])


def prepare_action(item, project, folder, index, audit):
    object_fields(item)
    nonempty_text(item.get('reason'), 1048576)
    kind = item.get('kind')
    if kind == 'host':
        return host_action(item)
    if kind in {'edit', 'create', 'skill_backup'}:
        return prepare_local(item, project, folder, index)
    if kind == 'archive':
        object_fields(item, 'kind id reason')
        action = audit['actions'][item['id']]
        validate_location(action, project, folder.name, False)
        return dict(action, kind=kind, reason=item['reason'], run=folder.name)
    raise ValueError('Unknown action kind')


def preview(args, folder):
    spec = load(args.spec)
    object_fields(spec, {'actions': list, 'comments': list})
    require_items(spec['actions'])
    require_bound(len(spec['actions']), 100, 'Plan exceeds 100 actions')
    for note in spec['comments']:
        bounded_text(note, 2000)
    audit = load(folder / 'audit.json')
    require_equal(
        audit.get('version'),
        3,
        'Fresh plans require a current audit; old receipts support recovery only',
    )
    project = guarded(audit['project'])
    actions = [
        prepare_action(item, project, folder, index, audit) for index, item in enumerate(spec['actions'])
    ]
    reject_overlaps(actions)
    plan = dict(
        format='codex-detox-plan-v3',
        run=folder.name,
        project=str(project),
        findings_revision=load_findings(folder)['revision'],
        actions=actions,
        comments=spec['comments'],
    )
    require_bound(
        len(record_bytes(plan)), 1048576, 'Plan exceeds private record bound; split the reviewed work'
    )
    path = folder / 'plan.json'
    previous = load(path) if path.exists() else None
    if previous is None or previous['format'] == 'codex-detox-plan-v4':
        plan, snapshots = manifest(plan)
        if previous is not None:
            require_equal(
                digest(previous),
                digest(plan),
                'Plan immutable; use a new audit for changed targets/effects',
            )
        for token, data in snapshots.items():
            target = snapshot_path(folder, token)
            if previous is not None or target.exists():
                require_equal(digest(load(target)), token, 'Plan snapshot changed')
            else:
                save(target, data, overwrite=False)
    if path.exists():
        require_equal(
            digest(load(path)),
            digest(plan),
            'Plan immutable; use a new audit for changed targets/effects',
        )
    else:
        save(path, plan, overwrite=False)
    print(json.dumps(dict(plan, actions=actions), indent=2))
    print('Confirmation:', digest(plan))


def verify_locals(plan, record, restored=None):
    for index in record['completed'] if restored is None else restored:
        action = plan['actions'][index]
        kind = action['kind']
        if kind == 'host':
            continue
        record['verification_failure'] = index
        if kind in {'archive', 'skill_backup'}:
            expected = (
                dict(source='match', backup='absent')
                if restored is not None
                else dict(source='absent', backup='match')
            )
            if kind == 'archive' and restored is None:
                expected['keep'] = 'match'
            expect_state(backup_state(action), expected)
        else:
            expected = FILE_RESTORED if restored is not None else FILE_PUBLISHED
            expect_state(file_state(action, record['steps'][index]), expected[kind])
        record.pop('verification_failure')


def check_completion(plan, record):
    verify_locals(plan, record)
    if record['cursor'] == len(plan['actions']):
        record['status'] = 'complete'
    record.pop('error', None)
    record['skipped'] = []


def provider_step(plan, record, receipt, observed_path, retry):
    index = record['cursor']
    action = plan['actions'][index]
    step = record['steps'][index]
    pending = step.get('phase') == 'awaiting-provider'
    require_equal(
        pending or record['status'] in {'ready', 'blocked', 'local-intent'},
        True,
        'Receipt phase refuses execution',
    )
    host_action(action)
    require_items(observed_path, 'Read authoritative provider state before admission or reconciliation')
    value = load(observed_path)
    object_fields(value, 'provider id origin observed_at source', state=dict)
    require_equal(
        (value['provider'], value['id'], value['origin']),
        (action['provider'], action['id'], 'live'),
        'Need matching authoritative live observation',
    )
    nonempty_text(value['source'], 1048576)
    timestamp = datetime.fromisoformat(value['observed_at'])
    require_equal(timestamp.tzinfo is None, False, 'Observation requires a time zone; reread provider')
    require_equal(
        -30 <= (datetime.now(timezone.utc) - timestamp).total_seconds() <= 300,
        True,
        'Observation stale or future-dated; reread provider',
    )
    if not pending:
        require_equal(
            digest(value['state']),
            digest(action['before']),
            'Host before-state differs from approved plan',
        )
        if 'last_read' in step:
            require_equal(
                timestamp > datetime.fromisoformat(step['last_read']),
                True,
                'Obtain a new observation after the previous attempt',
            )
        attempt = uuid.uuid4().hex
        store_observation(record, receipt, dict(value, attempt=attempt))
        step.update(
            phase='awaiting-provider',
            attempt=attempt,
            last_read=timestamp.isoformat(),
            admitted_at=now(),
        )
        record.update(status='awaiting-provider', pending=index, skipped=[])
        record.pop('error', None)
        save(receipt, record)
        print(
            json.dumps(
                dict(
                    dispatch_granted=True,
                    attempt=step['attempt'],
                    action=action,
                    scope='ONLY this successful uninterrupted invocation; one call. Resumed/readers observation-only.',
                )
            )
        )
        return
    # Legacy attempts retain a timestamped observation summary. Never infer
    # ordering from a missing boundary or a caller-supplied attempt label.
    history = record.get('observations', [])
    boundary = step.get('admitted_at') or (history[-1].get('recorded_at') if history else None)
    if not boundary:
        raise ValueError('Unknown admission time. Preserve pending receipt for manual reconciliation')
    floor = max(
        datetime.fromisoformat(boundary), datetime.fromisoformat(step.get('last_read', boundary))
    )
    if not floor < timestamp <= datetime.now(timezone.utc):
        raise ValueError('Need an independent read after admission and the last observation')
    desired = dict(action['before'], **action['after'])
    result = {digest(action['before']): 'unchanged', digest(desired): 'desired'}.get(
        digest(value['state']), 'unknown'
    )
    event = dict(value, assessment=result, causation='not established', attempt=step.get('attempt'))
    if result == 'unchanged' and retry is not None:
        event['retry_decision_ref'] = retry
    store_observation(record, receipt, event)
    step['last_read'] = timestamp.isoformat()
    record.update(
        status='blocked',
        error='Unchanged uncertain attempt needs actual retry decision; unknown state remains blocked',
    )
    if result == 'desired':
        step.update(phase='done', observed_completion=True)
        append_unique(record['completed'], index)
        record.update(cursor=index + 1, pending=None, status='ready')
        check_completion(plan, record)
    elif result == 'unchanged' and retry is not None:
        step['phase'] = 'retry-ready'
        record.update(status='ready', pending=None, retry_decision_ref=retry)
        record.pop('error', None)
    save(receipt, record)
    print(receipt)


def unstarted(record):
    # A saved receipt alone does not establish intent to change a target.
    return not any(record['steps']) and not record['completed']


def preflight(folder, plan, record, receipt):
    project = Path(plan['project'])
    record['preflight_complete'] = False
    for index, action in enumerate(plan['actions']):
        if action['kind'] == 'host':
            continue
        try:
            check_operation(expanded(folder, action), project)
        except (ValueError, OSError) as exc:
            record['preflight_failure'] = dict(index=index, source=action['source'])
            raise ValueError(f"Preflight failed for action {index} ({action['source']}): {exc}") from exc
    record.update(preflight_complete=True, skipped=[])
    record.pop('error', None)
    save(receipt, record)


def advance(folder, plan, record, observed_path, reconcile, retry):
    receipt = folder / 'receipt.json'
    if unstarted(record):
        preflight(folder, plan, record, receipt)
    if record['cursor'] >= len(plan['actions']):
        if record['status'] == 'blocked':
            check_completion(plan, record)
            save(receipt, record)
        print(receipt)
        return
    index = record['cursor']
    action = plan['actions'][index]
    step = record['steps'][index]
    pending = step.get('phase') == 'awaiting-provider'
    require_equal(
        reconcile,
        pending,
        'Use reconcile only for a pending host attempt; pending readers never dispatch',
    )
    if not pending:
        verify_locals(plan, record)
    if pending or action['kind'] == 'host':
        provider_step(plan, record, receipt, observed_path, retry)
        return
    require_equal(
        record['status'] in {'ready', 'blocked', 'local-intent'}, True, 'Receipt phase refuses execution'
    )
    action = expanded(folder, action)
    record.update(status='local-intent', pending=index)
    save(receipt, record)
    if action['kind'] in {'skill_backup', 'archive'}:
        backup_skill(action, step, record, receipt)
    else:
        publish_file(action, step, record, receipt)
    append_unique(record['completed'], index)
    record.update(cursor=index + 1, pending=None, status='ready')
    if record['cursor'] == len(plan['actions']):
        check_completion(plan, record)
    else:
        record.pop('error', None)
        record['skipped'] = []
    save(receipt, record)
    print(receipt)


def open_receipt(args, folder, plan, verified=None):
    receipt = folder / 'receipt.json'
    if verified is not None:
        record = verified
    elif receipt.exists():
        record = load_receipt(receipt)
    else:
        require_items(
            args.command != 'undo',
            'Missing execution receipt. Preserve recovery files for manual inspection',
        )
        decision_reference(args.approval_ref)
        record = observation_record(
            format=plan['format'],
            plan_hash=args.confirm,
            project=plan['project'],
            approval_ref=args.approval_ref,
            status='ready',
            cursor=0,
            steps=[{} for a in plan['actions']],
            completed=[],
            pending=None,
            skipped=[],
            preflight_complete=False,
        )
    require_equal(
        (record.get('format'), record.get('plan_hash')),
        (plan['format'], args.confirm),
        'Existing receipt differs from immutable plan',
    )
    if args.command == 'reconcile':
        index = record['cursor']
        require_items(
            index < len(plan['actions'])
            and plan['actions'][index]['kind'] == 'host'
            and record['steps'][index].get('phase') == 'awaiting-provider',
            'Use reconcile only for a pending host attempt',
        )
    if args.command != 'undo' and (record['status'] == 'restored' or record.get('direction') == 'undo'):
        raise ValueError('Undo started; new cleanup needs a fresh audit')
    for action in plan['actions']:
        if action['kind'] == 'host':
            host_action(action)
    if args.command != 'undo' and unstarted(record):
        check_revision(folder, plan)
    migrate_observations(record, receipt)
    if not isinstance(record, Progress):
        record = Progress(record)
    if not receipt.exists():
        save(receipt, record, overwrite=False)
    return record


def check_revision(folder, plan):
    report = load_findings(folder)
    require_equal(
        plan['findings_revision'],
        report['revision'],
        'Review changed. Start a fresh audit before execution',
    )


def decision_reference(value):
    nonempty_text(value, 2000)


def execute(args, folder):
    if args.approval_ref is not None or args.command == 'undo':
        decision_reference(args.approval_ref)
    if args.retry_decision_ref is not None:
        decision_reference(args.retry_decision_ref)
    plan = load(folder / 'plan.json')
    receipt = folder / 'receipt.json'
    require_equal(args.confirm, digest(plan), 'Exact plan confirmation required')
    reject_overlaps(
        plan['actions'], legacy_recovery=args.command in ('undo', 'reconcile') and receipt.exists()
    )
    targets = [plan['project'], *action_targets(plan['actions'], dependencies=True)]
    with mutation_scope(
        receipt, targets, progress=args.command != 'undo', plan_token=args.confirm
    ) as reserve:
        fence(folder, receipt)
        record = open_receipt(args, folder, plan, getattr(reserve, 'record', None))
        reserve()
        save(folder / 'fence.json', {'receipt': str(receipt), 'reserved_plan': args.confirm})
        record.pop('preflight_failure', None)
        record.pop('verification_failure', None)
        try:
            if args.command == 'undo':
                undo_plan(plan, record, receipt, args.approval_ref)
            else:
                advance(
                    folder,
                    plan,
                    record,
                    args.observed,
                    args.command == 'reconcile',
                    args.retry_decision_ref,
                )
        except (OSError, ValueError) as exc:
            # A refused command before any transition cannot revoke completion.
            if record['status'] in {'complete', 'restored'}:
                raise
            record.update(status='blocked', error=str(exc))
            if 'preflight_failure' in record:
                failed = record['preflight_failure']['index']
                record['skipped'] = [i for i in range(len(plan['actions'])) if i != failed]
            elif 'verification_failure' in record and args.command != 'undo':
                record['skipped'] = [
                    i for i in range(record['cursor'], len(plan['actions'])) if not record['steps'][i]
                ]
            elif args.command != 'undo':
                record['skipped'] = list(range(record['cursor'] + 1, len(plan['actions'])))
            save(receipt, record)
            raise


def undo_plan(plan, record, receipt, approval):
    started = set(record['completed'])
    started.update(i for i, step in enumerate(record['steps']) if step)
    if any(plan['actions'][i]['kind'] == 'host' for i in started):
        raise ValueError(
            'Host recovery needs supported same-provider controls and independent verification; local undo held'
        )
    materialized = {i: expanded(receipt.parent, plan['actions'][i]) for i in started}
    record.update(undo_approval_ref=approval, direction='undo', status='restoring')
    save(receipt, record)
    for index in sorted(started, reverse=True):
        record.undo_index = index
        action = plan['actions'][index]
        if action['kind'] in {'skill_backup', 'archive'}:
            backup_skill(action, record['steps'][index], record, receipt, undo=True)
        else:
            undo_file(materialized[index], record['steps'][index], record, receipt)
        require_equal(
            record['steps'][index].get('undone'),
            True,
            'Started local step remains unresolved; terminal undo refused',
        )
    verify_locals(plan, record, restored=started)
    record['undo_observation'] = (
        'Every started local step observed restored; untouched future steps were not executed'
    )
    record.pop('error', None)
    record.update(status='restored', pending=None)
    save(receipt, record)
    print(receipt)


def main():
    common = {
        '--run': dict(required=True),
        '--confirm': dict(required=True),
        '--approval-ref': {},
        '--observed': dict(type=Path),
        '--retry-decision-ref': {},
    }
    commands = {name: (execute, common) for name in ['next', 'reconcile', 'undo']}
    commands['preview'] = (
        preview,
        {'--run': dict(required=True), '--spec': dict(type=Path, required=True)},
    )
    args = command_args(__doc__, commands=commands, dest='command')
    folder = run_path(args.run)
    with file_lock(folder):
        args.callback(args, folder)


if __name__ == '__main__':
    try:
        main()
    except (OSError, ValueError, TypeError, KeyError) as exc:
        sys.exit(f'Workflow stopped: {exc}')
