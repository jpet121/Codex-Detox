"""Gather evidence without running project code."""

from datetime import datetime, timezone

from core import CONFIG, Path, check, digest, guard, hashlib, os, raw, re, stat

PERSONAL = Path.home() / ".agents/skills"


def finding(area, title, detail, source):
    return dict(
        id=digest([area, title, str(source), detail]),
        area=area,
        title=title,
        detail=detail,
        source=str(source),
        folder=str(Path(source).parent),
        actions=["Keep", "Manual review"],
        origin="local",
        coverage="Local filesystem",
        observed_at=datetime.now(timezone.utc).isoformat(),
    )


def movable(p):
    check(
        p.name != "codex-detox" and not Path(__file__).resolve().is_relative_to(p),
        "Executing kit is protected",
    )
    if p.exists():
        header = (
            raw(p / "SKILL.md").decode("utf-8-sig").replace(chr(13), "").split(chr(10) + "---", 1)[0]
        )
        check(
            not re.search(r"""(?m)^name:[ ]*['"]?codex-detox['"]?[ ]*$""", header), "Kit name protected"
        )
    import subprocess as sp

    for parent in p.parents:
        if (parent / ".git").exists():

            def git(*args, optional=False):
                r = sp.run(
                    ["git", "--no-optional-locks", "--literal-pathspecs", "-C", str(parent), *args],
                    env={k: v for k, v in os.environ.items() if not k.startswith("GIT_")},
                    timeout=10,
                    capture_output=True,
                )
                check(
                    r.returncode == 0 or optional and r.returncode == 1, "Cannot verify Git ownership"
                )
                return r.stdout

            name = p.relative_to(parent).as_posix()
            check(
                not git("ls-files", "-z", "--", name)
                and (
                    not git("rev-parse", "--verify", "-q", "HEAD", optional=True)
                    or not git("ls-tree", "-z", "HEAD", "--", name)
                ),
                "Tracked skill",
            )
            return guard(os.fsdecode(git("rev-parse", "--absolute-git-dir").strip()))
    return None


def destination(p, project, run):
    metadata = movable(p)
    base = metadata / "codex-detox-backups" if metadata else project / ".codex-detox-backups"
    return base / run / p.name


def validate_archive(x, project, run):
    check(set(x) == {"source", "keep", "backup", "fingerprint"})
    p = guard(x["source"])
    other = guard(x["keep"])
    check(p.parent == project / ".agents/skills" and other.parent == PERSONAL and other != p)
    check(guard(x["backup"]) == destination(p, project, run), "Backup path changed")


def bundle(p, legacy=False):
    doc = p / "SKILL.md"
    if legacy:
        check(list(p.iterdir()) == [doc])
        return digest([raw(doc).hex(), stat.S_IMODE(doc.stat().st_mode)])
    header = raw(doc).decode("utf-8-sig").replace("\r\n", "\n").split("\n---", 1)
    check(
        len(header) == 2
        and header[0].startswith("---\n")
        and re.search(r"""(?m)^name:\s*['"]?[a-z0-9-]+['"]?\s*$""", header[0]),
        "Missing skill name",
    )
    items = {}
    todo = [p]
    size = 0
    while todo:
        q = guard(todo.pop())
        s = q.stat()
        check(
            q.name != ".git" and len(q.relative_to(p).parts) <= 64,
            "Embedded repository or excessive depth",
        )
        if q.is_dir():
            val = "directory"
            for child in q.iterdir():
                check(len(items) + len(todo) < 4095, "Skill too large")
                todo.append(child)
        else:
            size += s.st_size
            check(size <= 33554432)
            val = hashlib.sha256(raw(q, 33554432)).hexdigest()
        items[q.relative_to(p).as_posix()] = [val, stat.S_IMODE(s.st_mode)]
    return digest(items)


def roots(p):
    boundary = next((q for q in (p, *p.parents) if (q / ".git").exists()), p)
    while True:
        yield p
        if p == boundary:
            return
        p = p.parent


def _folders(store, rows):
    if not store.exists():
        return ()
    try:
        folders = sorted(guard(store).iterdir())
    except (OSError, ValueError):
        rows.append(finding("Skills", "Unavailable store", "Check access or links", store))
        return ()
    return folders


def _server_state(settings):
    if not isinstance(settings, dict):
        return "Invalid server settings"
    return "Disabled in configuration" if settings.get("enabled") is False else "Declared"


def skills(project, run):
    rows = []
    actions = {}
    known = {}
    for store in dict.fromkeys([PERSONAL, *(p / ".agents/skills" for p in roots(project))]):
        folders = _folders(store, rows)
        for p in folders:
            if p.name.startswith("."):
                continue
            try:
                f = bundle(p)
            except (ValueError, OSError):
                rows.append(
                    finding(
                        "Skills", "Incomplete skill", "Check the manifest, links and file sizes.", p
                    )
                )
                continue
            twin = known.get(f)
            row = finding(
                "Skills",
                "Duplicate bundle" if twin else "Installed skill",
                "Matches " + str(twin) if twin else "Usage unknown",
                p,
            )
            rows.append(row)
            if store == PERSONAL:
                known[f] = p
            if twin and store == project / ".agents/skills" and store != PERSONAL:
                try:
                    backup = destination(p, project, run)
                except (ValueError, OSError):
                    continue
                action = dict(source=str(p), keep=str(twin), fingerprint=f, backup=str(backup))
                row["id"] = digest(action)
                actions[row["id"]] = action
                row["actions"].append("Archive project copy")
    return rows, actions


def _inspect_rules(file, data, project, locations, rows):
    from routes import LINK, lines, target

    folder = file.parent
    for n, line in lines(data):
        loc = f"{file}:{n}"
        rule = line.removeprefix("- ").strip()
        if len(rule) >= 25 and not rule.startswith(("#", "|")):
            locations.setdefault(rule, []).append(loc)
        if folder == project:
            continue
        for m in LINK.finditer(line):
            route = target(m[1])
            if not route or Path(route).is_absolute() or ".." in Path(route).parts:
                continue
            if not guard(folder / route).exists():
                rows.append(finding("Memory", "Missing route target", loc + " → " + m[1], loc))


def _connectors(p, rows):
    for file in dict.fromkeys([CONFIG / "config.toml", *(q / ".codex/config.toml" for q in roots(p))]):
        if not file.exists():
            continue
        import tomllib

        try:
            servers = tomllib.loads(raw(file).decode()).get("mcp_servers", {})
            check(isinstance(servers, dict))
            for name, settings in servers.items():
                state = _server_state(settings)
                rows.append(
                    finding(
                        "Connectors", name, state + " • verify permissions and live availability", file
                    )
                )
        except (ValueError, OSError, TypeError):
            rows.append(
                finding("Connectors", "Configuration unavailable", "Check format and access", file)
            )


def _folder_rules(folder, project, locations, rows):
    for name in ("AGENTS.override.md", "AGENTS.md"):
        file = folder / name
        if not file.exists():
            continue
        try:
            data = raw(file).decode("utf-8-sig")
            if not data:
                continue
            rows.append(
                finding(
                    "Memory",
                    "Instruction file",
                    "Check scope, conflicting rules and missing guidance.",
                    file,
                )
            )
            _inspect_rules(file, data, project, locations, rows)
        except (OSError, ValueError):
            rows.append(
                finding("Memory", "Manual review", "Unable to inspect instructions safely.", file)
            )
        break


def instruction_inventory(project, profile_state=False):
    from routes import route_inventory

    rows = route_inventory(project, finding, profile_state)
    locations = {}

    for folder in dict.fromkeys([CONFIG, *roots(project)]):
        _folder_rules(folder, project, locations, rows)
    for refs in locations.values():
        if len(refs) > 1:
            rows.append(
                finding(
                    "Memory",
                    "Repeated instruction text",
                    chr(10).join(refs) + " — check intent before consolidating.",
                    refs[0],
                )
            )
    return rows


def scan_rows(p, run, profile):
    rows, actions = skills(p, run)
    rows.extend(instruction_inventory(p, profile))
    _connectors(p, rows)
    for area, gap in zip(
        ["Interface", "Memory", "Skills", "Connectors", "Schedules"],
        [
            "Chat and pin history",
            "Semantic conflicts",
            "Actual use",
            "Live permissions",
            "Provider results",
        ],
    ):
        rows.append(finding(area, "Coverage", "Verify separately — " + gap.lower() + ".", p))
    return rows, actions
