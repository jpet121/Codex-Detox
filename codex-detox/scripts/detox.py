"""Start with scan --project PATH. Review privately before authorizing any change."""

import argparse

from core import (
    LIMIT,
    STATE,
    Path,
    check,
    cli,
    digest,
    guard,
    json,
    load,
    lock,
    os,
    run_path,
    save,
    sys,
    text_ok,
    uid,
    write_new,
)


def observed(a, legacy=False):
    from journal import observed as inspect

    return inspect(a, legacy)


def status(run, summary=False):
    d = run_path(run)
    if (d / "run.json").exists():
        print(json.dumps(load(d / "run.json")))
    else:
        print("Run metadata unavailable. Inspect legacy audit and receipts.")
    for name in ["fence.json", "schedule-receipt.json", "receipt.json"]:
        if not (d / name).exists():
            continue
        record = load(d / name, 8 * LIMIT)
        view = {k: record.get(k) for k in ("status", "cursor", "direction")} if summary else record
        print(name, json.dumps(view))
        if "ids" in record:
            audit = load(d / "audit.json")
            legacy = audit.get("version", 1) == 1
            paths = {key: observed(audit["actions"][key], legacy) for key in record["ids"]}
            print("Current paths: " + json.dumps(paths))

    if summary:
        print("Read full receipts and observation history before recovery. No approval granted.")


def render(d, rows):
    check(len({r["id"] for r in rows}) == len(rows), "Duplicate findings")
    data = dict(items=rows, revision=digest(rows))
    assets = Path(__file__).resolve().parents[1] / "assets"
    payload = json.dumps(dict(data, run=d.name)).replace("<", "\\u003c")
    import html

    summary = html.escape(chr(10).join(x["title"] + " — " + x["detail"] for x in rows))
    page = (
        '<!doctype html><html lang="en"><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1"><title>Codex Detox review</title><style>'
        + (assets / "report.css").read_text(encoding="utf8")
        + "</style><body><main><h1>Review your setup</h1><p>Nothing is selected. Export choices and comments for review. Approval is separate.</p><noscript><pre>"
        + summary
        + '</pre></noscript><div id="rows"></div><button id="export">Export review</button> <label>Import review <input type="file" id="import"></label><p role="status" id="notice"></p></main><script type="application/json" id="data">'
        + payload
        + "</script><script>"
        + (assets / "report.js").read_text(encoding="utf8")
        + "</script></body></html>"
    )
    tmp = d / uid()
    write_new(tmp, page.encode())
    save(d / "findings.json", data)
    os.replace(tmp, guard(d / "report.html"))


def _parser():
    p = argparse.ArgumentParser(description=__doc__)
    commands = p.add_subparsers(dest="command", required=True)
    flags = {
        "summary": dict(action="store_true"),
        "profile-state": dict(action="store_true"),
        "index": dict(action="store_true"),
        "item": dict(type=int, action="append", required=True),
        "id": {},
        "revision": {},
    }
    for cmd, options in dict(
        scan="project profile-state",
        latest="",
        list="",
        status="summary",
        findings="index id revision",
        select="item",
        annotate="notes",
        observe="notes",
        preview="selection",
        apply="selection confirm",
        undo="confirm",
    ).items():
        sub = commands.add_parser(cmd)
        if cmd not in ("scan", "latest"):
            sub.add_argument("--run", required=True)
        for flag in options.split():
            sub.add_argument("--" + flag, **flags.get(flag, {"required": True}))
    return p


def _scan(a):
    from inventory import datetime, scan_rows, timezone

    project = guard(a.project)
    check(project.is_dir() and not STATE.is_relative_to(project), "Choose a folder outside run storage")
    d = guard(STATE / uid())
    d.mkdir(mode=0o700, parents=True)
    rows, actions = scan_rows(project, d.name, a.profile_state)
    meta = dict(run=d.name, project=str(project))
    save(
        d / "run.json",
        dict(
            meta,
            host=sys.platform,
            observed_at=datetime.now(timezone.utc).isoformat(),
            scope=[str(project)],
        ),
    )
    save(d / "audit.json", dict(version=3, actions=actions, project=str(project)))
    save(d / "observations.json", [])
    render(d, rows)
    save(STATE / "latest.json", meta)
    print(d / "report.html")
    return


def _choices(d, a):
    cmd = a.command
    actions = load(d / "audit.json")["actions"]
    if cmd == "list":
        for i, v in enumerate(actions.values(), 1):
            print(f"{i}. Archive {v['source']}")
        if not actions:
            print("No eligible project archives.")
        return
    check(len(set(a.item)) == len(a.item) and all(1 <= i <= len(actions) for i in a.item))
    path = d / ("choices-" + uid() + ".json")
    save(path, dict(run=a.run, ids=[list(actions)[i - 1] for i in a.item]))
    print(path)


def _observation(x, events):
    from inventory import finding

    check(set(x) == set("area id title origin source observed_at window coverage metadata".split()))
    check(x["origin"] in ["local", "config", "live", "cache", "export", "user-note"])
    check(all(text_ok(x[k]) for k in x if k != "metadata"))
    identity = x["id"], x["area"], x["source"]
    check(all((e["id"], e["area"], e["source"]) != identity for e in events))
    m = x["metadata"]
    check(
        isinstance(m, dict)
        and set(m)
        <= set(
            "status scheduled updated_at enabled model run_counts last_use category loaded tool_count recurring_tokens deferred_tokens input_tokens cached_tokens output_tokens permissions estimate_method project".split()
        )
    )
    detail = json.dumps(m)
    check(len(detail) <= 20000)
    row = finding(x["area"], x["title"], detail, x["source"])
    row.update(
        id=digest([x["area"], x["source"], x["id"]]), folder=m.get("project") or "Personal setup"
    )
    row.update({k: x[k] for k in ["origin", "observed_at", "window", "coverage"]})
    return row


def notes(d, a):
    from inventory import finding

    items = load(d / "findings.json")["items"]
    events = load(d / "observations.json")
    batch = load(a.notes)
    check(isinstance(batch, list) and 0 < len(batch) <= 1000)
    for x in batch:
        check(
            x["area"] in ["Memory", "Skills", "Interface", "Schedules", "Connectors"]
            and text_ok(x["title"])
        )
        if a.command == "observe":
            row = _observation(x, events)
            events.append(x)
        else:
            check(set(x) == {"area", "title", "detail"} and text_ok(x["detail"]))
            row = finding(x["area"], x["title"], x["detail"], "Review note")
            row["origin"] = "user-note"
        items.append(row)
    check(len(json.dumps(events, ensure_ascii=False, indent=2).encode()) <= LIMIT)
    render(d, items)
    save(d / "observations.json", events)
    print(d / "report.html")


def main():
    p = _parser()
    a = p.parse_args()
    cmd = a.command
    if cmd == "scan":
        return _scan(a)
    if cmd == "latest":
        print(json.dumps(load(STATE / "latest.json")))
        return
    d = run_path(a.run)
    if cmd == "status":
        return status(a.run, a.summary)
    if cmd == "findings":
        from brief import findings

        return findings(a.run, a.index, a.id, a.revision)
    if cmd in ("list", "select"):
        return _choices(d, a)
    with lock():
        if cmd in ("annotate", "observe"):
            return notes(d, a)
        from journal import execute

        execute(d, a)


if __name__ == "__main__":
    cli(main)
