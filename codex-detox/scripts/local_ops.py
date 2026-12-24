"""Recover by observing exclusive moves. Never replace a project file."""

from core import Path, check, exclusive_move, guard, raw, stat, text_ok, uid, write_new
from inventory import PERSONAL, bundle, movable

move = exclusive_move


def identity(p):
    s = p.stat()
    return [s.st_dev, s.st_ino, stat.S_IMODE(s.st_mode)]


def _host(item):
    check(set(item) == set("provider id control before after recovery kind reason".split()))
    check(all(text_ok(item[x]) for x in ("provider", "id", "control", "recovery")))
    b = item["before"]
    a = item["after"]
    check(
        isinstance(b, dict)
        and isinstance(a, dict)
        and a
        and a.keys() <= b.keys()
        and any(a[x] != b[x] for x in a)
    )
    return item


def _file_inputs(a, p, root):
    k = a["kind"]
    check(set(a) == {"source", "kind", "reason", "proposed_file"})
    check(
        p.is_relative_to(root)
        and p != root
        and ".git" not in p.relative_to(root).parts
        and not p.is_relative_to(Path(__file__).resolve().parents[1]),
        "Select an ordinary project file outside Git metadata and the running kit",
    )
    check(p.parent.is_dir() and (p.exists() == (k == "edit")))
    b = raw(guard(a["proposed_file"]))
    a.update(proposed=b.hex(), original=raw(p).hex() if p.exists() else None)


def _skill_inputs(a, p, root):
    k = a["kind"]
    check(p.parent in [root / ".agents/skills", PERSONAL] and not p.name.startswith("."))
    if k == "skill_backup":
        check(set(a) == set("source kind reason confirmed_scope dependency_reviewed evidence".split()))
        check(
            a["dependency_reviewed"] is True
            and a["confirmed_scope"] == str(p.parent)
            and isinstance(a["evidence"], list)
            and a["evidence"]
            and all(map(text_ok, a["evidence"]))
        )
        a["fingerprint"] = bundle(p)
    movable(p)


def prepare(item, audit, run):
    k = item["kind"]
    check(text_ok(item["reason"]))
    root = guard(audit["project"])
    if k == "host":
        return _host(item)
    a = item.copy()
    if k == "archive":
        check(set(a) == {"id", "kind", "reason"})
        from inventory import validate_archive

        validate_archive(audit["actions"][item["id"]], root, run)
        a.update(audit["actions"][item["id"]])
        a["recovery"] = a.pop("backup")
    p = guard(a["source"])
    if k in ("edit", "create"):
        _file_inputs(a, p, root)
    elif k in ("skill_backup", "archive"):
        _skill_inputs(a, p, root)
    else:
        raise ValueError("Unsupported action")
    a.setdefault("recovery", str(p.with_name(".detox-recovery-" + uid())))
    check(not guard(a["recovery"]).exists())
    a["identity"] = identity(p) if p.exists() else None
    validate(a)
    return a


def validate(a):
    if a["kind"] == "host":
        return
    p = guard(a["source"])
    check(not guard(a["recovery"]).exists(), "Recovery path occupied")
    check((identity(p) if p.exists() else None) == a["identity"], "Source replaced")
    if "fingerprint" in a:
        movable(p)
        check(bundle(p) == a["fingerprint"])
        if "keep" in a:
            check(bundle(guard(a["keep"])) == a["fingerprint"])
    elif a["original"] is not None:
        check(raw(p).hex() == a["original"], "Source changed")


def skill(a, undo, rename, legacy=False):
    p = guard(a["source"])
    r = guard(a["recovery"])
    if "keep" in a:
        check(bundle(guard(a["keep"]), legacy) == a["fingerprint"], "Kept skill changed")
    movable(p)
    src, dst = (r, p) if undo else (p, r)

    def valid(x):
        check(bundle(x, legacy) == a["fingerprint"], "Bundle changed")
        if "identity" in a:
            check(identity(x) == a["identity"])

    if src.exists():
        valid(src)
        check(not dst.exists())
        dst.parent.mkdir(mode=0o700, parents=True, exist_ok=True)
        rename(src, dst)
    check(not src.exists())
    valid(dst)


def change(a, undo=False):
    if "fingerprint" in a:
        return skill(a, undo, move)
    p = guard(a["source"])
    r = guard(a["recovery"])
    cap = r / "captured"
    new = r / "proposed"
    retired = r / "undo-published"
    old = a["original"]
    wanted = a["proposed"]

    def matches(q, data):
        return q.exists() and raw(q).hex() == data

    def original(q):
        return old is not None and matches(q, old) and identity(q) == a["identity"]

    def published(q):
        from core import load

        return matches(q, wanted) and load(r / "publication.json") == identity(q)

    if not r.exists():
        validate(a)
        if undo:
            return
        r.mkdir(mode=0o700)
    if old is not None:
        snap = r / "snapshot"
        if not snap.exists():
            check(original(p))
            write_new(snap, bytes.fromhex(old))
        check(matches(snap, old))
    if undo:
        if cap.exists():
            check(original(cap), "Captured original changed")
        if p.exists() and not original(p):
            check((old is None or cap.exists()) and not new.exists() and published(p), "Later edit")
            move(p, retired)
        if retired.exists():
            check(published(retired))
        if cap.exists():
            move(cap, p)
        check(original(p) if old is not None else not p.exists(), "Restore conflict")
        return
    if not new.exists() and (not p.exists() or original(p)):
        check(not (r / "publication.json").exists(), "Published object missing")
        check(not retired.exists())
        write_new(new, bytes.fromhex(wanted))
        if old is not None:
            new.chmod(a["identity"][2] & 0o777)
    if new.exists():
        from core import save

        if not (r / "publication.json").exists():
            save(r / "publication.json", identity(new), unique=True)
        check(published(new))
    if old is not None:
        if not cap.exists():
            check(original(p))
            move(p, cap)
        if not original(cap):
            if not p.exists():
                move(cap, p)
            raise ValueError("Intervening writer")
    if new.exists():
        check(matches(new, wanted))
        move(new, p)
    check(published(p) and (old is None or original(cap)), "Publication conflict")


def verify(a, undo):
    p = guard(a["source"])
    r = guard(a["recovery"])
    if "fingerprint" in a:
        check(bundle(p if undo else r) == a["fingerprint"] and not (r if undo else p).exists())
        if "keep" in a:
            check(bundle(Path(a["keep"])) == a["fingerprint"])
    else:
        expected = a["original" if undo else "proposed"]
        check(
            not p.exists() if expected is None else raw(p).hex() == expected, "Later changes detected"
        )
        if not undo:
            from core import load

            check(identity(p) == load(r / "publication.json"))
            if a["original"] is not None:
                check(
                    raw(r / "captured").hex() == a["original"]
                    and identity(r / "captured") == a["identity"]
                )
