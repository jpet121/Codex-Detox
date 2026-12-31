"""Read bounded files and guard private records and cooperative filesystem operations."""
import argparse
import ctypes
import hashlib
import json
import math
import os
import re
import stat
import sys
import uuid
from decimal import Decimal, InvalidOperation
from functools import wraps
from contextlib import contextmanager, ExitStack
from datetime import datetime, timezone
from pathlib import Path

HOME = Path.home()
CONFIG = Path(os.environ.get('CODEX_HOME', HOME / '.codex')).absolute()
STATE = CONFIG / 'detox-runs'
PERSONAL = HOME / '.agents/skills'
ASSETS = Path(__file__).resolve().parents[1] / 'assets'
RECORD_LIMIT=1048576
LEGACY_RECEIPT_LIMIT=8388608


def command_args(description, flags=None, commands=None, dest=argparse.SUPPRESS):
    parser=argparse.ArgumentParser(description=description)
    for name,options in (flags or {}).items():
        parser.add_argument(name,**options)
    if commands:
        group=parser.add_subparsers(dest=dest,required=True)
        for name,(callback,options) in commands.items():
            command=group.add_parser(name)
            command.set_defaults(callback=callback)
            for flag,settings in options.items():
                command.add_argument(flag,**settings)
    return parser.parse_args()


def digest(value):
    return hashlib.sha256(json.dumps(value, sort_keys=True).encode()).hexdigest()


def now():
    return datetime.now(timezone.utc).isoformat()


def object_fields(value, schema=None, **fields):
    if not isinstance(value,dict):
        raise ValueError('Expected a JSON object')
    if isinstance(schema,str):
        schema=dict.fromkeys(schema.split(),str)
    if schema is None:
        require_equal(fields,{},'Typed fields require a schema')
        return
    schema={**schema,**fields}
    if set(value)!=set(schema):
        raise ValueError('Unknown or missing object fields')
    for key,kind in schema.items():
        if type(value[key]) is not kind:
            raise ValueError(f'Invalid field type: {key}')


def require_equal(actual, expected, message):
    if actual!=expected:
        raise ValueError(message)


def require_items(values, message='Select at least one item'):
    if not values:
        raise ValueError(message)


def append_unique(items, value):
    if value not in items:
        items.append(value)


def claim_id(value, seen, allowed):
    if value not in allowed or value in seen:
        raise ValueError('Unknown or repeated identifier')
    seen.add(value)


def nonempty_text(value, limit=2000):
    bounded_text(value,limit)
    if not value.strip():
        raise ValueError('Expected nonempty text')


def bounded_text(value, limit):
    if not isinstance(value,str) or len(value)>limit:
        raise ValueError('Expected bounded text')


def require_bound(value, maximum, message):
    if value>maximum:
        raise ValueError(message)


def observe_paths(expectations, reader, field=None, **options):
    result={}
    for role,(path,expected) in expectations.items():
        try:
            path=guarded(path)
            if not path.exists():
                result[role]='absent'
                continue
            actual=reader(path,**options)
            if field is not None:
                actual=actual[field]
            result[role]='match' if actual==expected else 'changed'
        except (ValueError,OSError) as exc:
            result[role]=f'unverified: {exc}'
    return result


def state_is(actual, expected):
    return all(actual.get(role)==value for role,value in expected.items())


def expect_state(actual, expected):
    if not state_is(actual,expected):
        raise ValueError(f'Path state requires reconciliation: observed {format_state(actual)}; required {format_state(expected)}')


def format_state(state):
    return ' | '.join(f'{role}: {value}' for role,value in state.items())


def action_targets(actions, dependencies=False):
    fields=['source','backup','recovery']
    if dependencies:
        fields.append('keep')
    targets=[]
    for action in actions:
        if action.get('kind')=='host':
            targets.append(('provider',action['provider'],action['id']))
            # Compatibility schedules carry no provider, so serialize possible
            # aliases by ID as well as preserving existing provider reservations.
            if dependencies:
                targets.append(('legacy-schedule',action['id']))
        else:
            targets.extend(os.path.normcase(os.path.abspath(action[k])) for k in fields if k in action)
    return targets


def reject_overlaps(actions, *, legacy_recovery=False):
    # Already-started older plans may have a conflicting unstarted action.
    # Preserve the original source checks for reconciliation and undo only.
    if legacy_recovery:
        actions = [a if a.get('kind')=='host' else
                   {k:v for k,v in a.items() if k not in ('backup','recovery')} for a in actions]
    targets=action_targets(actions)
    if len(set(targets))!=len(targets):
        raise ValueError('Overlapping targets/alternatives need separate review')
    local={Path(target) for target in targets if isinstance(target,str)}
    ancestors={parent for target in local for parent in target.parents}
    if local & ancestors:
        raise ValueError('Parent/child local targets overlap')
    for action in actions:
        if 'keep' in action:
            retained=Path(os.path.normcase(os.path.abspath(action['keep'])))
            if retained in ancestors or retained in local or any(p in local for p in retained.parents):
                raise ValueError('Plan writes to a retained skill or its parent')


def guarded(path):
    path = Path(os.path.abspath(path))
    for node in [*reversed(path.parents), path]:
        try:
            info = node.lstat()
        except FileNotFoundError:
            continue
        if stat.S_ISLNK(info.st_mode) or getattr(info, 'st_file_attributes', 0) & 1024:
            raise ValueError(f'Linked path requires manual review: {node}')
    return path


def read_bytes(path, limit=1048576):
    path = guarded(path)
    if not stat.S_ISREG(path.stat().st_mode):
        raise ValueError(f'Not a regular file: {path}')
    flags = getattr(os, 'O_NONBLOCK', 0) | getattr(os, 'O_NOFOLLOW', 0)
    with open(path, 'rb', opener=lambda name, mode: os.open(name, mode | flags)) as stream:
        if not stat.S_ISREG(os.fstat(stream.fileno()).st_mode):
            raise ValueError(f'Not a regular file: {path}')
        data = stream.read(limit + 1)
    if len(data) > limit:
        raise ValueError(f'Bounded read exceeded: {path}')
    return data


def file_identity(path, limit=1048576):
    path = guarded(path)
    before = path.stat()
    if not stat.S_ISREG(before.st_mode) or before.st_nlink != 1:
        raise ValueError(f'Only ordinary single-link files support automatic operations: {path}')
    data = read_bytes(path, limit)
    after = guarded(path).stat()
    if (not os.path.samestat(before, after) or after.st_nlink != 1
            or before.st_mode != after.st_mode or before.st_mtime_ns != after.st_mtime_ns
            or before.st_size != after.st_size or len(data) != before.st_size):
        raise ValueError(f'File changed during identity check: {path}')
    return dict(device=before.st_dev, inode=before.st_ino, mode=stat.S_IMODE(before.st_mode),
                sha256=hashlib.sha256(data).hexdigest())


def _unique_fields(pairs):
    obj = dict(pairs)
    if len(obj) != len(pairs):
        raise ValueError('Duplicate JSON field')
    return obj


def _finite_number(text):
    number = float(text)
    if not math.isfinite(number):
        raise ValueError('Non-finite JSON number')
    # A dispatch decision must not equate distinct provider revisions after
    # float parsing. Keep only numbers whose serialized decimal value survives.
    try:
        if Decimal(text) != Decimal(str(number)):
            raise ValueError('Inexact JSON number. Use an exact string for high precision values')
    except InvalidOperation as exc:
        raise ValueError('Invalid JSON decimal') from exc
    return number


def _check_depth(value, depth=0):
    if depth > 128:
        raise ValueError('Excessive JSON nesting')
    if isinstance(value, dict):
        value = value.values()
    elif not isinstance(value, list):
        return
    for child in value:
        if isinstance(child, (dict, list)):
            _check_depth(child, depth + 1)


def decode_record(raw):
    """Use one unambiguous interpretation for imported and persisted decisions."""
    try:
        value = json.loads(raw, object_pairs_hook=_unique_fields,
                           parse_float=_finite_number, parse_constant=_finite_number)
        _check_depth(value)
        return value
    except RecursionError as exc:
        raise ValueError('Excessive JSON nesting') from exc


def load(path):
    return decode_record(read_bytes(path))


def load_receipt(path):
    return decode_receipt(path, read_bytes(path,LEGACY_RECEIPT_LIMIT))


def decode_receipt(path, raw, *, header=False):
    value=decode_record(raw)
    object_fields(value)
    if not header and 'step_checkpoint' in value:
        from progress import replay
        value = replay(path, value)
    if 'archive_cursor' in value:
        from journal import replay_cursor
        replay_cursor(path, value)
    if value.get('observation_storage')=='files-v1':
        require_bound(len(raw),RECORD_LIMIT,'Current receipt exceeds its record bound')
    return value


def record_bytes(value):
    _check_depth(value)
    return json.dumps(value,ensure_ascii=False,allow_nan=False,indent=2).encode('utf-8')


def save(path, value, overwrite=True):
    if isinstance(value,dict) and hasattr(value,"head"):
        from progress import Progress, checkpoint
        if isinstance(value,Progress):
            value = checkpoint(path, value)
    payload=record_bytes(value)
    require_bound(len(payload),RECORD_LIMIT,'Record exceeds private byte bound; retain the last usable record')
    publish_bytes(path, payload, overwrite=overwrite)


def publish_bytes(path, payload, *, overwrite=False, prefix='.record-'):
    """Publish pre-bounded private bytes and clean up only our own temporary file."""
    path = guarded(path)
    path.parent.mkdir(parents=True, exist_ok=True, mode=0o700)
    temp = path.with_name(prefix + uuid.uuid4().hex)
    identity = None
    try:
        with _private_stream(temp) as stream:
            identity = os.fstat(stream.fileno())
            _write_synced(stream, payload)
        os.chmod(temp, 0o600)
        if overwrite:
            temp.replace(path)
        else:
            exclusive_move(temp,path)
    except BaseException as failure:
        if identity is not None:
            try:
                if not identity.st_ino or not os.path.samestat(identity,temp.lstat()):
                    raise ValueError('Temporary file identity changed or unavailable')
                temp.unlink()
            except FileNotFoundError:
                pass
            except (OSError, ValueError) as cleanup:
                raise OSError(f'{failure}; could not clean {temp}: {cleanup}') from failure
        raise


def _private_stream(path):
    return open(guarded(path), 'xb', opener=lambda name, flags: os.open(name, flags, 0o600))


def _write_synced(stream, data):
    if stream.write(data) != len(data):
        raise OSError("Incomplete write to private file")
    stream.flush()
    os.fsync(stream.fileno())


def write_exclusive(path, data, mode):
    with _private_stream(path) as stream:
        _write_synced(stream, data)
    os.chmod(path,mode)


def run_path(run):
    if not isinstance(run, str) or not re.fullmatch('[a-f0-9]{32}', run):
        raise ValueError('Invalid run identity')
    folder = guarded(STATE / run)
    if not (folder / 'audit.json').is_file():
        raise ValueError('Unknown run')
    marker = guarded(folder/'.publication.json')
    if marker.exists():
        from review import recover_publication
        with file_lock(folder):
            if marker.exists():
                recover_publication(folder)
    return folder


def exclusive_move(source, target):
    source, target = guarded(source), guarded(target)
    if os.name == 'nt':
        os.rename(source, target)
        return
    api = ctypes.CDLL(None, use_errno=True)
    if sys.platform.startswith('linux') and hasattr(api, 'renameat2'):
        result = api.renameat2(-100, os.fsencode(source), -100, os.fsencode(target), 1)
    elif sys.platform == 'darwin' and hasattr(api, 'renamex_np'):
        result = api.renamex_np(os.fsencode(source), os.fsencode(target), 4)
    else:
        raise ValueError('Exclusive rename unsupported; keep target for manual review')
    if result != 0:
        code = ctypes.get_errno()
        raise OSError(code, os.strerror(code), str(target))


@contextmanager
def file_lock(directory):
    directory = guarded(directory)
    directory.mkdir(parents=True, exist_ok=True, mode=0o700)
    with guarded(directory / 'operation.lock').open('a+b') as stream:
        info=os.fstat(stream.fileno())
        require_equal(stat.S_ISREG(info.st_mode),True,'Lock must be a regular file')
        require_equal(info.st_nlink,1,'Lock must have a single link')
        if os.name == 'nt':
            import msvcrt
            if stream.tell() == 0:
                stream.write(b'0')
                stream.flush()
            stream.seek(0)
            msvcrt.locking(stream.fileno(), msvcrt.LK_NBLCK, 1)
        else:
            import fcntl
            fcntl.flock(stream.fileno(), fcntl.LOCK_EX | fcntl.LOCK_NB)
        try:
            yield
        finally:
            if os.name == 'nt':
                stream.seek(0)
                msvcrt.locking(stream.fileno(), msvcrt.LK_UNLCK, 1)
            else:
                fcntl.flock(stream.fileno(), fcntl.LOCK_UN)


def run_writer(function):
    """Serialize the entire read/modify/write cycle with plan admission."""
    @wraps(function)
    def locked(run, *args, **kwargs):
        with file_lock(run_path(run)):
            return function(run, *args, **kwargs)
    return locked


@contextmanager
def mutation_scope(receipt, targets, *, progress=False, plan_token=None):
    """Read status from the referenced receipt; treat pointers only as locations."""
    # Workflow owns its run lock, and publishes this marker only after
    # reserving every target. Other runs cannot take any of those pointers
    # while the owner is unfinished. Admission, final steps and undo retain
    # the full lock set. Missing or interrupted admission takes the slow path.
    if progress and plan_token and receipt.exists():
        project = CONFIG/'detox-locks'/digest(os.path.normcase(os.path.abspath(targets[0])))
        marker = receipt.parent/'fence.json'
        pointer = project/'active.json'
        with file_lock(project):
            raw = read_bytes(receipt, LEGACY_RECEIPT_LIMIT)
            record = decode_receipt(receipt, raw, header=True)
            size = record.get('step_checkpoint', {}).get('size', len(record.get('steps', ())))
            if (record.get('plan_hash') == plan_token
                    and record.get('status') in {'ready','blocked','local-intent','awaiting-provider'}
                    and record.get('direction') != 'undo'
                    and record['cursor']+1 < size
                    and marker.exists() and load(marker) == dict(receipt=str(receipt), reserved_plan=plan_token)
                    and pointer.exists() and load(pointer)['receipt'] == str(receipt)):
                # Reuse this verified expansion only within the locked command.
                def reserved():
                    if record.get('observation_storage')=='files-v1':
                        require_equal(read_bytes(receipt, LEGACY_RECEIPT_LIMIT), raw, 'Receipt changed during admission')
                    else:
                        load_receipt(receipt)
                reserved.record = decode_receipt(receipt, raw)
                yield reserved
                return
    from reservations import overlapping_owners
    root = CONFIG/'detox-locks'
    keys = {}
    for i,target in enumerate(targets):
        if isinstance(target,tuple):
            keys[digest(target)] = None
        else:
            path = os.path.normcase(os.path.abspath(target))
            keys[digest(path)] = path if i else None
    local = {Path(path) for path in keys.values() if path}
    with ExitStack() as stack:
        # Hold the gate only through checking and publishing reservations.
        # Keep exact target locks until the operation itself has finished.
        registration = stack.enter_context(ExitStack())
        if local:
            guarded(root).mkdir(parents=True, exist_ok=True, mode=0o700)
            registration.enter_context(file_lock(root/'registration'))
        for key in sorted(keys):
            stack.enter_context(file_lock(root/key))
        checked = set()
        pending = []
        for key,path in keys.items():
            pointer = root/key/'active.json'
            if pointer.exists():
                entry = load(pointer)
                owner = Path(entry['receipt'])
                if owner == receipt:
                    if 'local_path' in entry:
                        continue
                elif owner not in checked:
                    require_finished(owner, receipt)
                    checked.add(owner)
            pending.append((pointer,path))
        for owner,directory in overlapping_owners(root,local,receipt,keys):
            # A concurrent undo may still show a terminal status until its
            # first write. Check the lock as well as the persisted state.
            with file_lock(directory):
                if owner not in checked:
                    require_finished(owner,receipt)
                    checked.add(owner)
        # Reuse the verified expansion only within this lock scope. A new
        # or migrated receipt needs a fresh read before publishing pointers.
        snapshot = None
        def reserve():
            if snapshot is None:
                load_receipt(receipt)
            else:
                require_equal(read_bytes(receipt, LEGACY_RECEIPT_LIMIT), snapshot, 'Receipt changed during admission')
            for pointer,path in pending:
                save(pointer, {'receipt':str(receipt), 'local_path':path})
            registration.close()
        if plan_token and receipt.exists():
            raw = read_bytes(receipt, LEGACY_RECEIPT_LIMIT)
            reserve.record = decode_receipt(receipt, raw)
            if reserve.record.get('observation_storage') == 'files-v1':
                snapshot = raw
        yield reserve


def require_finished(receipt, own):
    if receipt == own:
        return
    record = load_receipt(receipt)
    # Older schedule preparation could leave a reservation before the first
    # admission. Only an untouched, identity-bound initial record is releasable.
    plan = record.get('plan')
    if (record.get('status') == 'new' and isinstance(plan, dict)
            and receipt.name == 'schedule-'+digest(plan.get('id'))+'.json'
            and plan.get('run') == receipt.parent.name and record.get('confirmation') == digest(plan)
            and record.get('observation_storage') == 'files-v1'
            and record.get('observation_count') == 0 and record.get('observations') == []
            and record.get('observation_head') is None):
        return
    if record.get('status') not in {'applied','restored','complete','paused','resumed'}:
        raise ValueError(f'Overlapping unfinished plan: {receipt}')


def fence(folder, own=None):
    """Check the shared pending host/mixed receipt before compatibility operations."""
    pointer = folder / 'fence.json'
    if pointer.exists():
        require_finished(Path(load(pointer)['receipt']),own)
    existing = folder / 'receipt.json'
    if existing.exists():
        require_finished(existing,own)
