"""Read bounded files and guard private records and cooperative filesystem operations."""
import argparse
import ctypes
import hashlib
import json
import os
import re
import stat
import sys
import uuid
from contextlib import contextmanager, ExitStack
from datetime import datetime, timezone
from itertools import combinations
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
    fields=['source','backup','keep'] if dependencies else ['source']
    targets=[]
    for action in actions:
        if action.get('kind')=='host':
            targets.append(('provider',action['provider'],action['id']))
        else:
            targets.extend(os.path.normcase(os.path.abspath(action[k])) for k in fields if k in action)
    return targets


def reject_overlaps(actions):
    targets=action_targets(actions)
    if len(set(targets))!=len(targets):
        raise ValueError('Overlapping targets/alternatives need separate review')
    local=[Path(a['source']) for a in actions if a.get('kind')!='host']
    for first,second in combinations(local,2):
        if first.is_relative_to(second) or second.is_relative_to(first):
            raise ValueError('Parent/child local targets overlap')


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
    with path.open('rb') as stream:
        if not stat.S_ISREG(os.fstat(stream.fileno()).st_mode):
            raise ValueError(f'Not a regular file: {path}')
        data = stream.read(limit + 1)
    if len(data) > limit:
        raise ValueError(f'Bounded read exceeded: {path}')
    return data


def file_identity(path, limit=1048576):
    path=guarded(path)
    info=path.stat()
    if not stat.S_ISREG(info.st_mode) or info.st_nlink!=1:
        raise ValueError(f'Only ordinary single-link files support automatic operations: {path}')
    return dict(device=info.st_dev,inode=info.st_ino,mode=stat.S_IMODE(info.st_mode),sha256=hashlib.sha256(read_bytes(path,limit)).hexdigest())


def load(path):
    return json.loads(read_bytes(path))


def load_receipt(path):
    raw=read_bytes(path,LEGACY_RECEIPT_LIMIT)
    value=json.loads(raw)
    object_fields(value)
    if value.get('observation_storage')=='files-v1':
        require_bound(len(raw),RECORD_LIMIT,'Current receipt exceeds its record bound')
    return value


def record_bytes(value):
    return json.dumps(value,ensure_ascii=False,indent=2).encode('utf-8')


def save(path, value, overwrite=True):
    payload=record_bytes(value)
    require_bound(len(payload),RECORD_LIMIT,'Record exceeds private byte bound; retain the last usable record')
    path = guarded(path)
    path.parent.mkdir(parents=True, exist_ok=True, mode=0o700)
    temp = path.with_name('.record-' + uuid.uuid4().hex)
    write_exclusive(temp,payload,0o600)
    if overwrite:
        temp.replace(path)
    else:
        exclusive_move(temp,path)


def write_exclusive(path, data, mode):
    with guarded(path).open('xb') as stream:
        stream.write(data)
        stream.flush()
        os.fsync(stream.fileno())
    os.chmod(path,mode)


def run_path(run):
    if not isinstance(run, str) or not re.fullmatch('[a-f0-9]{32}', run):
        raise ValueError('Invalid run identity')
    folder = guarded(STATE / run)
    if not (folder / 'audit.json').is_file():
        raise ValueError('Unknown run')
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


@contextmanager
def mutation_scope(receipt, targets):
    """Read status from the referenced receipt; treat pointers only as locations."""
    keys = sorted({digest(p) if isinstance(p,tuple) else digest(os.path.normcase(os.path.abspath(p))) for p in targets})
    directories = [CONFIG / 'detox-locks' / key for key in keys]
    with ExitStack() as stack:
        for directory in directories:
            stack.enter_context(file_lock(directory))
        for directory in directories:
            pointer = directory / 'active.json'
            if pointer.exists():
                require_finished(Path(load(pointer)['receipt']),receipt)
        for directory in directories:
            save(directory / 'active.json', {'receipt':str(receipt)})
        yield


def require_finished(receipt, own):
    if receipt == own:
        return
    if load_receipt(receipt).get('status') not in {'applied','restored','complete','paused','resumed'}:
        raise ValueError(f'Overlapping unfinished plan: {receipt}')


def fence(folder, own=None):
    """Check the shared pending host/mixed receipt before compatibility operations."""
    pointer = folder / 'fence.json'
    if pointer.exists():
        require_finished(Path(load(pointer)['receipt']),own)
    existing = folder / 'receipt.json'
    if existing.exists():
        require_finished(existing,own)
