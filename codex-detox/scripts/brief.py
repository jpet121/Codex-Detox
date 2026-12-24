from core import check, digest, json, load, re, run_path


def findings(run, index=False, id=None, revision=None):
    data = load(run_path(run) / "findings.json")
    rows = data["items"]
    check(digest(rows) == data["revision"] and revision in (None, data["revision"]))
    if id is not None:
        matches = [x for x in rows if x["id"].startswith(id)]
        check(
            not index and revision and len(id) >= 8 and len(matches) == 1,
            "Supply a unique ID and current revision",
        )
        print(json.dumps(matches[0], ensure_ascii=False))
        return
    print("Read only. Revision", data["revision"])
    from collections import Counter

    counts = Counter(x["id"][:8] for x in rows)
    seen = {}
    for n, x in enumerate(rows, 1):
        print(
            n, x["id"][:8] if counts[x["id"][:8]] == 1 else x["id"], x["area"], x["title"], x["source"]
        )
        if index:
            continue
        detail = x["detail"]
        if x["title"] == "Conditional reading paths" and x.get("origin") == "local":
            key = re.sub(r"~\d+ tokens including ancestors", "~N tokens including ancestors", detail)
            if key in seen:
                detail = (
                    "Same paths as #" + str(seen[key]) + " " + ", ".join(re.findall(r"~\d+", detail))
                )
            else:
                seen[key] = n
        if x.get("origin") != "local":
            print(x["origin"], x["observed_at"], x["coverage"])
        print(detail)
