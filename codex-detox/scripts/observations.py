from datetime import datetime, timezone

from core import check, digest, hashlib, load, raw, save, text_ok, uid, write_new


def event(d, r, data):
    folder = d / "receipt-observations"
    folder.mkdir(exist_ok=True, mode=0o700)
    name = uid() + ".json"
    save(folder / name, dict(previous=r.get("observation_head"), observation=data), unique=True)
    r["observation_head"] = name
    r["observations"] = [dict(file=name, causation="not established")]
    r["observation_storage"] = "files-v1"


def migrate(d, r):
    if r.get("observation_storage") == "files-v1" or not r.get("observations"):
        return
    path = d / "receipt.json"
    data = raw(path, 8 << 20)
    archive = d / ("prior-" + uid() + ".json")
    write_new(archive, data)
    r.update(legacy_receipt_archive=str(archive), legacy_sha256=hashlib.sha256(data).hexdigest())
    for value in list(r["observations"]):
        event(d, r, value)
    save(path, r)


def inspect(path, a):
    x = load(path)
    check(set(x) == set("provider id observed_at source origin state".split()))
    check(
        x["provider"] == a["provider"]
        and x["id"] == a["id"]
        and x["origin"] == "live"
        and text_ok(x["source"])
    )
    age = (datetime.now(timezone.utc) - datetime.fromisoformat(x["observed_at"])).total_seconds()
    check(-30 <= age <= 300, "Get fresh provider evidence")
    state = digest(x["state"])
    return x, (
        "before"
        if state == digest(a["before"])
        else "after"
        if state == digest(a["before"] | a["after"])
        else "unknown"
    )
