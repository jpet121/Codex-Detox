"""Audit Codex setup and recover approved local changes."""

import json
import re
import sys
import uuid
from pathlib import Path

sys.dont_write_bytecode = True
from core import (
    exclusive_move,
    run_writer,
    command_args,
    STATE,
    guarded,
    load,
    load_receipt,
    save,
    digest,
    run_path,
    now,
    require_equal,
    require_items,
)
from inventory import (
    bundle,
    differences,
    skill_inventory,
    instruction_inventory,
    connector_inventory,
    finding,
)
from review import render, annotate, ingest, decode_selection
from brief import findings, load_findings
from journal import new_receipt, archive, observed


def scan(project, profile_state=False):
    project = guarded(project)
    if not project.is_dir():
        raise ValueError('Select an existing project folder')
    run = uuid.uuid4().hex
    folder = guarded(STATE / run)
    if folder.is_relative_to(project):
        raise ValueError('Private run storage must be outside the audited project; set CODEX_HOME')

    rows, actions = skill_inventory(project, run)
    rows += instruction_inventory(project, profile_state=profile_state) + connector_inventory(project)
    for area, detail in [
        ('Interface', 'Chat/sidebar/artifact/mod metadata not supplied; no idle/unused inference.'),
        (
            'Skills',
            'Standard personal/project/ancestor stores inspected; host effective/plugin/custom inventory and use remain unknown.',
        ),
        (
            'Memory',
            'Codex must assess meaning, conflicts, stale facts and important missing folder routes.',
        ),
        ('Schedules', 'Provider task/history/model evidence not supplied; no failing/stale inference.'),
        (
            'Connectors',
            'Configuration is not a live connection; loading/use/permission evidence unavailable.',
        ),
    ]:
        rows.append(finding(area, 'Coverage', detail, project))
    STATE.mkdir(parents=True, exist_ok=True, mode=0o700)
    for pending in STATE.glob('.scan-*'):
        print(f'Warning: unfinished or active scan staging directory {pending}', file=sys.stderr)
    stage = STATE / ('.scan-' + run)
    stage.mkdir(mode=0o700)
    draft = stage / run
    try:
        draft.mkdir(mode=0o700)
        save(draft / 'audit.json', dict(version=3, project=str(project), actions=actions))
        save(
            draft / 'run.json',
            dict(
                run=run,
                project=str(project),
                observed_at=now(),
                host=sys.platform,
                scope=[str(project)],
                next='Review findings in Codex; no changes approved',
            ),
        )
        save(draft / 'observations.json', [])
        render(draft, rows)
        exclusive_move(draft, folder)
    except BaseException:
        from review import clean_stage

        clean_stage(stage)
        raise
    try:
        stage.rmdir()
    except OSError as error:
        print(f'Warning: inspect {stage}: {error}', file=sys.stderr)
    save(STATE / 'latest.json', {'run': run, 'project': str(project)})
    print(folder / 'report.html')


def compare(run, left, right):
    """Compare two unchanged skill bundles from this run without saving a new record."""
    report = load_findings(run_path(run))

    def resolve(prefix):
        matches = [row for row in report['items'] if row['id'].startswith(prefix)]
        if len(prefix) < 8 or len(matches) != 1 or 'bundle_fingerprint' not in matches[0]:
            raise ValueError('Use a unique skill ID of at least eight characters from findings')
        row = matches[0]
        current = bundle(guarded(row['source']))
        require_equal(current['fingerprint'], row['bundle_fingerprint'], 'Bundle changed. Scan again')
        return row, current['manifest']

    a, first = resolve(left)
    b, second = resolve(right)
    require_equal(a['title'], b['title'], 'Choose two versions of the same skill')
    print(json.dumps(dict(left=a['source'], right=b['source'], changed=differences(first, second))))


def list_actions(run):
    audit = load(run_path(run) / 'audit.json')
    for index, action in enumerate(audit['actions'].values(), 1):
        print(f'{index}. Archive {action["source"]}')
    if not audit['actions']:
        print('No eligible project archives. Review the five-area report for other outcomes.')


def select(run, item):
    folder = run_path(run)
    keys = list(load(folder / 'audit.json')['actions'])
    require_items(item)
    require_equal(len(set(item)), len(item), 'Use distinct listed item numbers')
    require_equal(set(item).issubset(range(1, len(keys) + 1)), True, 'Use listed item numbers')
    path = folder / ('selection-' + uuid.uuid4().hex + '.json')
    save(path, dict(run=run, ids=[keys[n - 1] for n in item]))
    print(path)


def status(run, summary=False):
    folder = run_path(run)
    info = load(folder / 'run.json')
    print(json.dumps(info, indent=2))
    receipt = None
    schedules = sorted(
        p.name for p in folder.iterdir() if re.fullmatch(r'schedule-[0-9a-f]{64}\.json', p.name)
    )
    for file in ['receipt.json', *schedules, 'fence.json']:
        if (folder / file).exists():
            record = load_receipt(folder / file)
            if file.startswith('schedule-'):
                plan = record['plan']
                require_equal(
                    (plan['run'], 'schedule-' + digest(plan['id']) + '.json', digest(plan)),
                    (folder.name, file, record['confirmation']),
                    'Schedule receipt identity mismatch',
                )
                if summary:
                    print(
                        file,
                        'status',
                        record['status'],
                        'observation head',
                        record.get('observation_head'),
                    )
                    continue
            if file == 'fence.json' and summary:
                print(file, 'points to', record['receipt'])
                continue
            if file == 'receipt.json':
                receipt = record
            if summary:
                print(
                    file,
                    'status',
                    record.get('status', 'unknown'),
                    'direction',
                    record.get('direction', 'unknown'),
                    'pending/error fields',
                    [k for k in ('pending', 'error') if record.get(k) is not None],
                )
            else:
                print(file, json.dumps(record, indent=2))
    if summary:
        print('Orientation only. Read full status and history before recovery. No approval.')
    if receipt is not None and 'ids' in receipt:
        audit = load(folder / 'audit.json')
        current = {
            key: observed(audit['actions'][key], audit.get('version', 1) == 1) for key in receipt['ids']
        }
        if summary:
            from collections import Counter

            print(
                'Current paths by role and state:',
                dict(
                    Counter((role, state) for paths in current.values() for role, state in paths.items())
                ),
            )
        else:
            print('Current paths: ' + json.dumps(current, indent=2))


def latest():
    print(json.dumps(load(STATE / 'latest.json'), indent=2))


def archive_selection(folder, run, selection):
    selected = load(selection)
    path = folder / 'receipt.json'
    prior = load_receipt(path) if path.exists() else {}
    # A ready receipt or failed preflight is not durable move intent.
    started = bool(prior.get('pending') or prior.get('completed'))
    original = prior.get('review_binding')
    if started and original and 'items' in original:
        # Only the exact export already validated at admission may resume
        # after the live findings have changed. archive also checks the token.
        items, comments = original['items'], original['comments']
        expected = dict(
            format='codex-detox-review-v2',
            run=run,
            findings_revision=original['revision'],
            purpose='review-selection',
            approval=None,
            items=items,
            comments=comments,
        )
        require_equal(selected, expected, 'Resume with the original rich review')
    else:
        items, comments = decode_selection(folder, selected)
    ids = [item['id'] for item in items if item['action'] == 'Archive project copy']
    if selected.get('format') == 'codex-detox-review-v2':
        binding = dict(revision=selected['findings_revision'], items=items, comments=comments)
    elif prior and (started or original is None):
        # Preserve historical unbound approvals and started ID selections.
        binding = original
    else:
        report = load_findings(folder)
        binding = dict(revision=report['revision'])
    return ids, binding, comments


def bind_archive(run, selection=None, undo=False):
    folder = run_path(run)
    audit = load(folder / 'audit.json')
    if undo:
        receipt = load_receipt(folder / 'receipt.json')
        ids = receipt['ids']
        binding = receipt.get('review_binding')
        comments = []
    else:
        ids, binding, comments = archive_selection(folder, run, selection)
    require_equal(set(ids).issubset(audit['actions']), True, 'Unknown archive action')
    require_equal(len(set(ids)), len(ids), 'Repeated archive action')
    plan = [audit['actions'][key] for key in ids]
    token = digest([run, ids, plan] + ([binding] if binding else []))
    return dict(
        folder=folder, audit=audit, ids=ids, binding=binding, comments=comments, plan=plan, token=token
    )


@run_writer
def preview(run, selection):
    data = bind_archive(run, selection)
    audit = data['audit']
    require_equal(
        audit.get('version'), 3, 'Old audit supports recovery only; scan again for new changes'
    )
    current = skill_inventory(Path(audit['project']), run)[1]
    if any(current.get(key) != audit['actions'][key] for key in data['ids']):
        raise ValueError('Sources changed; perform a fresh audit')
    new_receipt(audit['actions'], data['ids'], data['token'], data['binding'])
    print(
        json.dumps(
            dict(
                actions=data['plan'],
                all_comments=data['comments'],
                effect='Project-local availability removed; retained personal scope may differ. Backups support undo.',
            ),
            indent=2,
        )
    )
    print('Confirmation:', data['token'])


@run_writer
def apply(run, selection, confirm):
    data = bind_archive(run, selection)
    require_items(data['ids'])
    require_equal(confirm, data['token'], 'Preview exact plan and supply its confirmation')
    if data['audit'].get('version') != 3:
        require_equal(data['audit'].get('version'), 2, 'Old audit supports undo only')
        require_equal(
            (data['folder'] / 'receipt.json').is_file(),
            True,
            'Old audit requires an existing bound receipt to resume',
        )
    archive(data['folder'], data['audit'], data['ids'], confirm, binding=data['binding'])


@run_writer
def undo(run, confirm):
    data = bind_archive(run, undo=True)
    require_items(data['ids'])
    require_equal(confirm, data['token'], 'Supply the original plan confirmation')
    archive(data['folder'], data['audit'], data['ids'], confirm, undo=True, binding=data['binding'])


COMMANDS = {
    'scan': (
        scan,
        {
            '--project': dict(type=Path, default=Path.cwd()),
            '--profile-state': dict(
                action='store_true',
                help='Profile managed state field sizes locally without reporting values',
            ),
        },
    ),
    'latest': (latest, {}),
    'compare': (compare, {'--left': dict(required=True), '--right': dict(required=True)}),
    'list': (list_actions, {}),
    'select': (select, {'--item': dict(type=int, action='append', required=True)}),
    'annotate': (annotate, {'--notes': dict(type=Path, required=True)}),
    'observe': (ingest, {'--notes': dict(type=Path, required=True)}),
    'findings': (findings, {'--index': dict(action='store_true'), '--id': {}, '--revision': {}}),
    'status': (status, {'--summary': dict(action='store_true')}),
    'preview': (preview, {'--selection': dict(type=Path, required=True)}),
    'apply': (apply, {'--selection': dict(type=Path, required=True), '--confirm': dict(required=True)}),
    'undo': (undo, {'--confirm': dict(required=True)}),
}


def main():
    commands = {
        name: (callback, flags | ({} if name in {'scan', 'latest'} else {'--run': dict(required=True)}))
        for name, (callback, flags) in COMMANDS.items()
    }
    arguments = vars(command_args(__doc__, commands=commands))
    callback = arguments.pop('callback')
    callback(**arguments)


if __name__ == '__main__':
    try:
        main()
    except (ValueError, OSError, KeyError, TypeError) as exc:
        sys.exit(f'Detox stopped: {exc}')
