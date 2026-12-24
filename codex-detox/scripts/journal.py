from core import (
    LIMIT,
    Path,
    check,
    close,
    digest,
    exclusive_move,
    fence,
    guard,
    json,
    load,
    save,
    text_ok,
)
from inventory import bundle, validate_archive
from local_ops import skill

safe_rename = exclusive_move


def observed(a, legacy=False):
    out = {}
    for key in ("source", "backup", "keep"):
        p = guard(a[key])
        try:
            if not p.exists():
                out[key] = "absent"
                continue
            out[key] = "match" if bundle(p, legacy) == a["fingerprint"] else "changed"
        except (OSError, ValueError):
            out[key] = "changed"
    return out


def _validate_choices(v, choices):
    for name, key in [("items", "action"), ("comments", "text")]:
        seen = set()
        for x in v[name]:
            i = x["id"]
            check(i in choices and i not in seen and set(x) == {"id", key})
            check(x[key] in choices[i] if key == "action" else text_ok(x[key]))
            seen.add(i)


def _move_items(path, r, actions, undo, legacy):
    ids = r["ids"]
    for j in reversed(range(len(ids))) if undo else range(len(ids)):
        x = actions[j]
        key = ids[j]
        if undo and key not in r["completed"]:
            pending = r.get("pending")
            if isinstance(pending, dict):
                pending = pending.get("id")
            if pending != key or not guard(x["recovery"]).exists():
                continue
        r["pending"] = key
        save(path, r)
        if not undo and key in r["completed"]:
            check(observed(x) == dict(source="absent", backup="match", keep="match"))
        else:
            skill(x, undo, safe_rename, legacy)
        if undo:
            r["completed"] = [i for i in r["completed"] if i != key]
        elif key not in r["completed"]:
            r["completed"].append(key)
        r["pending"] = None
        save(path, r)


def _resume(r, ids, token, original, binding, undo):
    if r:
        check(r["confirmation"] == token and r["ids"] == ids)
    else:
        r = dict(
            ids=ids,
            plan=original,
            approval_ref="Caller must retain separate approval evidence",
            confirmation=token,
            review_binding=binding,
            completed=[],
            status="ready",
        )
    if not undo:
        if r["status"] == "applied":
            raise ValueError("Already applied")
        check(r.get("direction") != "undo" and r["status"] != "restored")
    elif r["status"] == "restored":
        return
    return r


def _check_sources(actions):
    for x in actions:
        check(observed(x) == dict(source="match", backup="absent", keep="match"))


def decode(d, file, audit):
    v = load(file)
    check(v["run"] == d.name)
    if set(v) == {"ids", "run"}:
        ids = v["ids"]
        binding = None
    else:
        f = load(d / "findings.json")
        check(set(v) == set("run format findings_revision purpose approval items comments".split()))
        check(
            v["approval"] is None
            and v["purpose"] == "review-selection"
            and v["format"] == "codex-detox-review-v2"
        )
        check(v["findings_revision"] == f["revision"] == digest(f["items"]))
        choices = {x["id"]: x["actions"] for x in f["items"]}
        _validate_choices(v, choices)
        ids = [x["id"] for x in v["items"] if x["action"] == "Archive project copy"]
        binding = dict(revision=f["revision"], items=v["items"], comments=v["comments"])
    check(isinstance(ids, list) and len(ids) == len(set(ids)) and set(ids) <= audit["actions"].keys())
    return ids, binding


def _preview(version, actions, binding, token):
    check(version == 3)
    _check_sources(actions)
    effect = "Removes project copies. Personal availability may differ. Retain backups for undo."
    print(
        json.dumps(dict(actions=actions, review=binding, effect=effect), ensure_ascii=False, indent=2)
    )
    print("Confirmation", token)
    return


def execute(d, args):
    audit = load(d / "audit.json")
    version = audit.get("version", 1)
    path = d / "receipt.json"
    r = load(path, 8 * LIMIT) if path.exists() else {}
    undo = args.command == "undo"
    if undo:
        ids, binding = r["ids"], r.get("review_binding")
    else:
        ids, binding = decode(d, args.selection, audit)
    original = [audit["actions"][i] for i in ids]
    check(not (Path(audit["project"]) / ".codex-detox.lock").exists(), "Review older lock")
    check(len({x["source"] for x in original}) == len(original), "Repeated source")
    token = digest([d.name, ids, original] + ([binding] if binding else []))
    actions = [dict(x, kind="archive", recovery=x["backup"]) for x in original]
    for x in original:
        validate_archive(x, guard(audit["project"]), d.name)
    if args.command == "preview":
        return _preview(version, actions, binding, token)
    check(ids and args.confirm == token and (undo or version == 3 or (version == 2 and r)))
    r = _resume(r, ids, token, original, binding, undo)
    if r is None:
        return
    legacy = version == 1
    if not undo and not path.exists():
        _check_sources(actions)
    fence(d, actions, token)
    r.update(direction="undo" if undo else "apply", status="restoring" if undo else "applying")
    save(path, r)
    _move_items(path, r, actions, undo, legacy)
    r["status"] = "restored" if undo else "applied"
    save(path, r)
    close(d, token)
