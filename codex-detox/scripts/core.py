"""Private records, local exclusion and non-replacing moves."""

import hashlib
import json
import os
import re
import stat
import sys
from contextlib import contextmanager
from pathlib import Path

CONFIG = Path(os.environ.get("CODEX_HOME", Path.home() / ".codex")).absolute()
STATE = CONFIG / "detox-runs"
LIMIT = 1 << 20


def check(ok, why="Invalid or stale input"):
    if not ok:
        raise ValueError(why)


def uid():
    return os.urandom(16).hex()


def digest(x):
    return hashlib.sha256(json.dumps(x, sort_keys=True).encode()).hexdigest()


def guard(p):
    p = Path(p)
    check(
        p.is_absolute() and ".." not in p.parts and p.resolve() == p, "Use absolute paths without links"
    )
    for q in [p, *p.parents]:
        check(not q.is_symlink() and not getattr(q, "is_junction", lambda: False)(), "Linked path")
    return p


def raw(p, limit=LIMIT):
    p = guard(p)
    st = p.stat()
    check(
        stat.S_ISREG(st.st_mode) and st.st_nlink == 1 and st.st_size <= limit,
        "Unsafe or oversized file",
    )
    with p.open("rb") as f:
        check(os.path.samestat(st, os.fstat(f.fileno())))
        b = f.read(limit + 1)
    check(len(b) == st.st_size)
    return b


def load(p, limit=LIMIT):
    return json.loads(raw(p, limit).decode("utf-8-sig"))


def run_path(run):
    check(re.fullmatch("[0-9a-f]{32}", run), "Invalid run ID")
    d = guard(STATE / run)
    check(d.is_dir(), "Unknown run")
    return d


def exclusive_move(src, dst):
    guard(src)
    guard(dst)
    if os.name == "nt":
        return src.rename(dst)
    import ctypes as c

    lib = c.CDLL(None, use_errno=True)
    if sys.platform == "linux":
        rc = lib.renameat2(-100, os.fsencode(src), -100, os.fsencode(dst), 1)
    elif sys.platform == "darwin":
        rc = lib.renamex_np(os.fsencode(src), os.fsencode(dst), 4)
    else:
        raise OSError("Exclusive rename unsupported")
    if rc:
        raise OSError(c.get_errno(), os.strerror(c.get_errno()))


def write_new(p, b):
    with os.fdopen(
        os.open(guard(p), os.O_WRONLY | os.O_CREAT | os.O_EXCL | getattr(os, "O_BINARY", 0), 0o600),
        "wb",
    ) as f:
        f.write(b)
        f.flush()
        os.fsync(f)


def save(path, value, unique=False):
    data = json.dumps(value, ensure_ascii=False, indent=2, allow_nan=False).encode()
    check(len(data) <= LIMIT, "Record exceeds one MiB")
    p = guard(path)
    t = p.with_name(".record-" + uid())
    write_new(t, data)
    if unique:
        exclusive_move(t, p)
    else:
        os.replace(t, p)


@contextmanager
def lock():
    with guard(STATE / ".lock").open("a+b") as f:
        if os.name == "nt":
            import msvcrt

            f.seek(0)
            msvcrt.locking(f.fileno(), msvcrt.LK_NBLCK, 1)
        else:
            import fcntl

            fcntl.flock(f, fcntl.LOCK_EX | fcntl.LOCK_NB)
        yield


def fence(folder, actions, token):
    paths = []
    targets = []
    for a in actions:
        if a["kind"] == "host":
            targets.append([a["provider"], a["id"]])
            continue
        for k in ("source", "recovery", "keep"):
            if k in a:
                paths.append(str(guard(a[k])))
    for file in STATE.glob("*/fence.json"):
        other = load(file)
        if file.parent == folder:
            check(other.get("token") == token, "Other operation in this run")
            continue
        if other.get("status") == "closed":
            continue
        check("targets" in other and "paths" in other, "Review existing fence")
        check(not any(x in other["targets"] for x in targets), "Provider target busy")
        for a in map(Path, paths):
            for b in map(Path, other["paths"]):
                check(not a.is_relative_to(b) and not b.is_relative_to(a), "Path busy")
    save(folder / "fence.json", dict(token=token, status="open", paths=paths, targets=targets))


def close(folder, token):
    save(folder / "fence.json", dict(token=token, status="closed"))


def text_ok(s):
    return isinstance(s, str) and 0 < len(s.strip()) and len(s) <= 2000


def cli(fn):
    try:
        fn()
    except (ValueError, OSError, KeyError, TypeError, IndexError, RuntimeError) as e:
        sys.exit("Stopped: " + str(e))
