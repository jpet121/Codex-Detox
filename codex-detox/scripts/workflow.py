"""Preview a plan. Advance one approved step or reconcile a pending observation."""

import argparse

import local_ops as ops
import observations as history
from core import (
    LIMIT,
    check,
    cli,
    close,
    digest,
    fence,
    guard,
    json,
    load,
    lock,
    run_path,
    save,
    text_ok,
    uid,
)


def _restore(d, actions, r, token, approval):
    steps = r["steps"]
    path = d / "receipt.json"
    active = [j for j, x in enumerate(steps) if x]
    check(all(actions[j]["kind"] != "host" for j in active), "Review provider recovery separately")
    r.update(undo_ref=approval, started=active, status="restoring")
    save(path, r)
    for j in reversed(active):
        if steps[j].get("phase") == "restored":
            ops.verify(actions[j], True)
            continue
        ops.change(actions[j], True)
        steps[j]["phase"] = "restored"
        save(path, r)
    r.update(status="restored", pending=None)
    save(path, r)
    close(d, token)
    return


def _provider(d, r, a, args):
    """Return true only after observing the approved provider state."""
    steps = r["steps"]
    i = r["cursor"]
    path = d / "receipt.json"
    op = args.operation
    x, state = history.inspect(args.observed, a)
    if op == "next":
        check(state == "before", "Provider state changed")
        attempt = uid()
        history.event(d, r, x | dict(attempt=attempt))
        steps[i].update(phase="awaiting", attempt=attempt)
        r.update(status="awaiting-provider", pending=i)
        save(path, r)
        print(json.dumps(dict(dispatch_granted=True, attempt=attempt, action=a)))
        return False
    history.event(d, r, x | dict(attempt=steps[i]["attempt"], causation="not established"))
    if state != "after":
        if state == "before" and text_ok(args.retry_decision_ref):
            steps[i].update(phase="retry", retry_ref=args.retry_decision_ref)
            r.update(status="ready", pending=None)
        else:
            r.update(status="blocked")
        save(path, r)
        return False
    return True


def _receipt(d, data, token, args):
    path = d / "receipt.json"
    op = args.operation
    actions = data["actions"]
    if path.exists():
        r = load(path, 8 * LIMIT)
        check(r["plan_hash"] == token)
        history.migrate(d, r)
    else:
        check(op == "next")
        r = dict(
            format=data["format"],
            plan_hash=token,
            project=data["project"],
            approval_ref=args.approval_ref,
            status="ready",
            steps=[{} for _ in actions],
            cursor=0,
            pending=None,
            completed=[],
            observations=[],
            observation_head=None,
            observation_storage="files-v1",
        )
        save(path, r)
    return r


def _check_targets(actions):
    seen = []
    providers = set()
    for a in actions:
        if a["kind"] == "host":
            key = a["provider"], a["id"]
            check(key not in providers)
            providers.add(key)
            continue
        for k in ("source", "recovery", "keep"):
            if k not in a:
                continue
            p = guard(a[k])
            check(
                all(not q.is_relative_to(p) and not p.is_relative_to(q) for q in seen),
                "Overlapping plan",
            )
            seen.append(p)


def plan(d, spec):
    check(not (d / "receipt.json").exists() and not (d / "plan.json").exists(), "Use a fresh run")
    audit = load(d / "audit.json")
    check(audit.get("version") == 3 and not (guard(audit["project"]) / ".codex-detox.lock").exists())
    x = load(spec)
    check(
        set(x) == {"comments", "actions"}
        and isinstance(x["comments"], list)
        and all(map(text_ok, x["comments"]))
        and x["actions"]
    )
    actions = [ops.prepare(i, audit, d.name) for i in x["actions"]]
    _check_targets(actions)
    value = dict(
        format="independent-plan-1",
        run=d.name,
        project=audit["project"],
        actions=actions,
        comments=x["comments"],
    )
    save(d / "plan.json", value, unique=True)
    print(d / "plan.json")
    print("Review every step and obtain separate approval.", digest(value))


def _preflight(actions, steps, i):
    for j, b in enumerate(actions):
        if b["kind"] == "host":
            continue
        if j < i:
            ops.verify(b, False)
        elif not steps[j]:
            ops.validate(b)


def advance(d, args):
    data = load(d / "plan.json")
    token = digest(data)
    check(token == args.confirm and data["run"] == d.name and text_ok(args.approval_ref))
    check(
        data.get("format") == "independent-plan-1",
        "Use the originating kit for a different plan format",
    )
    actions = data["actions"]
    path = d / "receipt.json"
    op = args.operation
    r = _receipt(d, data, token, args)
    i = r["cursor"]
    steps = r["steps"]
    if op == "undo" and r["status"] == "restored":
        for j in r["started"]:
            ops.verify(actions[j], True)
        return
    check(op == "undo" or not r.get("undo_ref"), "Undo already started")
    if op != "undo":
        check(i < len(actions))
        a = actions[i]
        check((op == "reconcile") == (a["kind"] == "host" and r["pending"] is not None))
    fence(d, actions, token)
    try:
        if op == "undo":
            return _restore(d, actions, r, token, args.approval_ref)
        _preflight(actions, steps, i)
        if a["kind"] == "host":
            if not _provider(d, r, a, args):
                return
        else:
            check(op == "next")
            r.update(status="applying", pending=i)
            steps[i]["phase"] = "moving"
            save(path, r)
            ops.change(a)
        steps[i]["phase"] = "done"
        r["completed"].append(i)
        r.update(cursor=i + 1, pending=None, status="complete" if i + 1 == len(actions) else "ready")
        save(path, r)
        if r["status"] == "complete":
            close(d, token)
    except (ValueError, OSError, TypeError, KeyError) as e:
        r.update(status="blocked", error=str(e)[:500])
        save(path, r)
        raise


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("operation", choices=["preview", "next", "reconcile", "undo"])
    p.add_argument("--run", required=True)
    for key in ["spec", "confirm", "approval-ref", "observed", "retry-decision-ref"]:
        p.add_argument("--" + key)
    a = p.parse_args()
    d = run_path(a.run)
    with lock():
        if a.operation == "preview":
            plan(d, a.spec)
        else:
            advance(d, a)


if __name__ == "__main__":
    cli(main)
