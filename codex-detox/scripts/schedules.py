"""Pause and restore one schedule through separately authorized provider calls."""

import argparse

from core import check, cli, close, digest, fence, json, load, lock, run_path, save, text_ok


def main():
    p = argparse.ArgumentParser(description=__doc__)
    sequence = ["prepare", "verify", "prepare-undo", "verify-undo"]
    p.add_argument("operation", choices=["preview", *sequence])
    p.add_argument("--run", required=True)
    p.add_argument("--observed", required=True)
    p.add_argument("--confirm")
    a = p.parse_args()
    d = run_path(a.run)
    x = load(a.observed)
    check(
        set(x) == {"id", "title", "enabled"}
        and type(x["enabled"]) == bool
        and text_ok(x["title"])
        and text_ok(x["id"])
    )
    plan = dict(run=a.run, id=x["id"], title=x["title"], before=True, after=False)
    token = digest(plan)
    if a.operation == "preview":
        check(x["enabled"])
        print(json.dumps(plan))
        print("Confirmation", token)
        return
    check(a.confirm == token)
    with lock():
        receipt = d / "schedule-receipt.json"
        r = load(receipt) if receipt.exists() else dict(index=0, token=token, observations=[])
        i = sequence.index(a.operation)
        check(
            i == r["index"] and token == r["token"] and x["enabled"] == (i in [0, 3]),
            "Check provider state before continuing",
        )
        fence(d, [dict(kind="host", provider="schedule", id=x["id"])], token)
        r["observations"].append(x)
        r["index"] += 1
        save(receipt, r)
        if i % 2 == 0:
            print(json.dumps(dict(dispatch_granted=True, id=x["id"], enabled=not x["enabled"])))
        else:
            close(d, token)


if __name__ == "__main__":
    cli(main)
