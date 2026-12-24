"""Construct a bounded graph of required and conditional reads."""

from collections import Counter
from urllib.parse import unquote

from core import Path, guard, json, os, raw, re, stat

LINK = re.compile(r"\[[^]]*\]\(([^)]*)\)")
REF = re.compile(LINK.pattern + r"|(?<![\w:])([.\w/%-]+\.md)\b", re.I)
IGNORE = {
    ".git",
    ".ssh",
    ".gnupg",
    ".aws",
    ".runtime",
    ".venv",
    "node_modules",
    "__pycache__",
    ".cache",
    "dist",
    "build-cache",
}


def target(s):
    s = s.strip()
    if s.startswith("<") and s.endswith(">"):
        s = s[1:-1]
    if re.match(r"^(?:[a-z]+:|//|#)", s, re.I):
        return ""
    return unquote(s.split("#")[0])


def lines(text):
    fence = None
    prior = None
    for n, s in enumerate(text.splitlines(), 1):
        s = s.strip()
        if s.startswith(("~~~", "\x60\x60\x60")):
            if not fence:
                fence = s[:3]
            elif fence == s[:3]:
                fence = None
            continue
        if fence:
            continue
        if prior:
            n, s = prior[0], prior[1] + " " + s
            prior = None
        if re.search(r"\b(read|consult|follow|load)$", s, re.I) and "|" not in s:
            prior = n, s
            continue
        yield n, s


def _sentences(n, s, sections):
    for sentence in re.split(r"(?<=[.!?;])\s+", s):
        lower = sentence.lower()
        if not re.search(
            r"\b(read|reading|consult|use|follow|review|refer to|adhere to|load)\b", lower
        ):
            continue
        if re.search(r"\b(never|do not|selected run|exit code)\b", lower):
            continue
        if " through " in lower and lower.startswith("use "):
            continue
        refs = list(REF.finditer(sentence))
        for i, m in enumerate(refs):
            name = target(m[1] or m[2])
            if not name:
                continue
            context = (
                lower[: refs[0].start()]
                + " "
                + lower[m.end() : refs[i + 1].start() if i + 1 < len(refs) else None]
            )
            optional = (
                "file map" in m[0].lower()
                or any(sections.values())
                or re.search(
                    r"\b(if|when|applicable|only|as needed|for recovery|before applying|engineering changes|independent review|historical pointers|for human|for supported|file map|maintenance)\b|^for ",
                    context,
                )
            )
            yield n, name, "branch" if optional else "base", bool(m[1])


def _count_fields(p, counts):
    for k, v in json.loads(raw(p)).items():
        counts[
            k if k in ("snapshot", "history", "decisions", "actions", "outputs", "inputs") else "other"
        ] += len(json.dumps(v, ensure_ascii=False, separators=(",", ":")).encode())


def _table_refs(n, cells, table):
    for i, k in table.items():
        if i >= len(cells):
            continue
        for m in REF.finditer(cells[i]):
            if name := target(m[1] or m[2]):
                yield n, name, k, bool(m[1])


def _state_sizes(states, profile_state, emit, partial):
    if not states:
        return
    emit("Saved state", str(sum(p.stat().st_size for p in states)) + " bytes")
    if not profile_state:
        return
    used = ok = 0
    counts = Counter()
    for p in sorted(states, key=lambda x: -x.stat().st_size)[:32]:
        try:
            size = p.stat().st_size
            if used + size > 4194304:
                break
            used += size
            _count_fields(p, counts)
            ok += 1
        except (OSError, ValueError, AttributeError):
            pass
    if ok < len(states):
        partial("state profile skipped some records")
    emit(
        "Saved state field sizes",
        f"{ok}/{len(states)} managed states\n"
        + "\n".join(f"{k} — {v} bytes" for k, v in counts.items()),
    )


def _entries(root, files, emit, partial):
    entries = []
    plugins = []
    python = []
    for p in sorted(files):
        if p.name == "SKILL.md" and p.parent != root:
            emit("Nested skill", f"{p.stat().st_size} bytes", p)
        if p.name == "plugin.json" and p.parent.name == ".codex-plugin":
            plugins.append(p.parent.parent)
            emit("Plugin manifest", "Review declared components and activation separately.", p)
        if p.suffix == ".py" and not p.name.startswith("test_"):
            python.append(p)
        if p.name in ["AGENTS.override.md", "AGENTS.md", "TASKER.md"]:
            choices = [p.parent / x for x in ("AGENTS.override.md", "AGENTS.md", "TASKER.md")]
            if p == next(x for x in choices if x in files):
                entries.append(p)
    if python:
        from signals import analyze

        analyze(python, plugins, emit, partial)
    return entries


def _ordinary(p):
    try:
        st = p.lstat()
        return stat.S_ISREG(st.st_mode) and st.st_nlink == 1
    except OSError:
        return False


def _skip(p, jobs, ignored):
    if (
        p.name.startswith((".detox-recovery-", ".codex-detox-recovery-", ".codex-detox-backups"))
        or p.name in IGNORE
        or p.is_symlink()
        or getattr(p, "is_junction", lambda: False)()
    ):
        return True
    for job in jobs:
        if p.is_relative_to(job):
            parts = p.relative_to(job).parts
            if (
                len(parts) == 1
                and p.name in ("History", "Inputs", "Evidence")
                or len(parts) == 3
                and parts[0] == "Review"
                and p.name == "context"
            ):
                ignored[p.name] += 1
                return True
    return False


def _columns(cells):
    table = {
        i: ("out" if re.search("result|output|produce|save", x, re.I) else "branch")
        for i, x in enumerate(cells)
        if re.search("read|follow|consult|result|output|produce|save", x, re.I)
    }
    return table


def _discover(root, partial):
    files = set()
    states = []
    jobs = []
    ignored = Counter()

    for directory, dirs, names in os.walk(root, onerror=lambda e: partial("Directory access limited")):
        q = Path(directory)
        if len(files) > 10000:
            partial("File count limit")
            break
        if len(q.relative_to(root).parts) >= 6:
            dirs.clear()
            partial("Depth limit")
        if q != root and _ordinary(q / ".run.json"):
            if _ordinary(q / "state.json"):
                states.append(q / "state.json")
            dirs.clear()
            continue
        if q.parent.name == "Jobs" and all(_ordinary(q / f) for f in ["WORK.md", "decision.md"]):
            jobs.append(q)
        dirs[:] = sorted(p for p in dirs if not _skip(q / p, jobs, ignored))
        files.update(filter(_ordinary, (q / name for name in names)))
    return files, states, jobs, ignored


def _job_sizes(jobs, ignored, emit):
    if jobs:
        emit(
            "Job checkpoints",
            f"{len(jobs)} jobs. Excluded {ignored['History']} History folders and {sum(ignored.values()) - ignored['History']} input or evidence folders. "
            + str(sum((j / f).stat().st_size for j in jobs for f in ["WORK.md", "decision.md"]))
            + " bytes of job records.",
        )


def _links(p, text, root, files, history, emit):
    for n, s in lines(text):
        for m in LINK.finditer(s):
            name = target(m[1])
            if not name:
                continue
            q = Path(os.path.abspath(p.parent / name))
            if not q.is_relative_to(root):
                if "runs/" in name:
                    history.append(f"{p.relative_to(root)}:{n}")
            elif (
                q not in files
                and not IGNORE.intersection(q.relative_to(root).parts)
                and not any(x.is_symlink() for x in q.parents)
                and not q.exists()
            ):
                loc = f"{p}:{n}"
                emit("Missing route target", loc + " → " + m[1], loc)


def _branches(entry, branches, seen, walk, read, relative, emit, partial):
    queue = [(q, v, c, seen) for q, v, c in branches]
    costs = []
    nested = []
    while queue:
        q, v, c, prior = queue.pop(0)
        if q in prior:
            continue
        if len(costs) >= 32:
            partial("conditional route limit")
            break
        path = c + [relative(q)]
        visited = prior.copy()
        more = walk(q, visited, path)
        n = sum(read(x)[1] for x in visited)
        costs.append((n, " → ".join(path) + f" via {v} ~{(n + 3) // 4} tokens including ancestors."))
        if c:
            nested.append(v)
        queue.extend((x, y, z, visited) for x, y, z in more)
    if costs:
        emit(
            "Conditional reading paths",
            ("Showing 12 largest\n" if len(costs) > 12 else "")
            + "\n".join(s for _, s in sorted(costs, reverse=True)[:12]),
            entry,
        )
    if nested:
        emit("Nested conditional reads", "\n".join(nested), entry)


def _cost(entry, root, seen, read, relative, emit):
    total = sum(read(x)[0] for x in seen)
    chars = sum(read(x)[1] for x in seen)
    detail = [
        f"{len(seen)} unique files, {total} bytes, {chars} characters, ~{(chars + 3) // 4} tokens. Command output excluded."
    ]
    if total >= 8192:
        detail.append("Review large required reads.")
    for file, via in seen.items():
        detail.append(f"{relative(file)} — {read(file)[0]} bytes" + (" via " + via if via else ""))
    emit(
        "Instruction reading cost" if entry.parent == root else "Nested instruction reading cost",
        "\n".join(detail),
        entry,
    )


def edges(text):
    sections = {}
    table = {}
    for n, s in lines(text):
        heading = re.match(r"^(#+)\s+(.+)", s)
        if heading:
            depth = len(heading[1])
            sections = {k: v for k, v in sections.items() if k < depth}
            sections[depth] = bool(
                re.match("debug|maintain|recover|troubleshoot|optional", heading[2], re.I)
            )
            continue
        if "|" in s:
            cells = [x.strip() for x in s.strip("|").split("|")]
            if any(x.lower() in ("read", "follow", "consult") for x in cells):
                table = _columns(cells)
            else:
                yield from _table_refs(n, cells, table)
            continue
        table = {}
        yield from _sentences(n, s, sections)


def directives(text):
    for n, name, k, _ in edges(text):
        if k == "base":
            yield n, name


def route_inventory(project, finding, profile_state=False):
    root = guard(project)
    rows = []
    issues = set()
    history = []

    def emit(title, detail, p=root):
        rows.append(finding("Memory", title, detail, p))

    partial = issues.add
    files, states, jobs, ignored = _discover(root, partial)
    _job_sizes(jobs, ignored, emit)
    _state_sizes(states, profile_state, emit, partial)
    entries = _entries(root, files, emit, partial)
    cache = {}
    outputs = set()
    generated = set()

    def relative(p):
        return str(p.relative_to(root))

    def read(p):
        if p in cache:
            return cache[p]
        try:
            if len(cache) >= 64 or sum(x[0] for x in cache.values()) + p.stat().st_size > 4194304:
                raise ValueError()
            b = raw(p, 262144)
            text = b.decode("utf8")
            links = list(edges(text))
            cache[p] = (len(b), len(text), links)
            outputs.update(Path(name).name for _, name, k, _ in links if k == "out")
            _links(p, text, root, files, history, emit)
        except (OSError, ValueError):
            partial("File size, encoding or reading limit")
            cache[p] = (0, 0, [])
        return cache[p]

    def resolve(q, p, name, n, link):
        if not q.is_relative_to(root) or IGNORE.intersection(q.relative_to(root).parts):
            partial("excluded or external target")
            return None
        if q not in files and not link and p.name == "FILES.md" and root / name in files:
            q = root / name
        if q not in files:
            if q.name in outputs or "{" in name:
                generated.add(f"{relative(p)}:{n}")
            elif not link and root / name in files:
                partial("Check project-relative paths")
            else:
                partial("Unresolved or excluded route")
            return None
        return q

    def walk(start, seen, chain):
        pending = [(start, "")]
        branches = []
        while pending:
            p, via = pending.pop()
            if p in seen:
                continue
            if p.stat().st_size > 262144:
                partial("File size limit")
                continue
            seen[p] = via
            for n, name, k, link in read(p)[2]:
                if k == "out":
                    continue
                q = Path(os.path.abspath(p.parent / name))
                q = resolve(q, p, name, n, link)
                if q is None:
                    continue
                location = f"{relative(p)}:{n}"
                if k == "base":
                    pending.append((q, location))
                else:
                    branches.append((q, location, chain))
        return branches

    if len(entries) > 32:
        partial("Root limit")
    for entry in entries[:32]:
        seen = {}
        branches = walk(entry, seen, [])
        _cost(entry, root, seen, read, relative, emit)
        _branches(entry, branches, seen, walk, read, relative, emit, partial)
    if generated:
        emit("Generated job references", "\n".join(sorted(generated)))
    if history:
        emit("External historical references", "\n".join(history))
    if issues:
        emit("Partial instruction coverage", "\n".join(sorted(issues)))
    return rows
