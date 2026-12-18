"""Bounded offline estimates for explicit local reading instructions."""
from collections import deque
from itertools import islice
from pathlib import Path
from urllib.parse import unquote
import os
import re

from core import guarded, read_bytes
from plugin_audit import plugin_findings

SKIP = {'.git', '.hg', '.svn', '.venv', 'venv', '.runtime', 'node_modules',
        '__pycache__', '.cache', '.codex', '.aws', '.ssh', '.gnupg', 'vendor'}
MAX_FILES = 64
MAX_DIRS = 512
MAX_DEPTH = 6
MAX_BYTES = 262144
MAX_ENTRIES = 10000
READ = re.compile(
    r'^\s*(?:(?:[-*+]|\d+[.)])\s+)?'
    r'(?:(?:you must|must|always|you are required to)\s+)?'
    r'(?:(?:read|load|review|consult|open|follow|adhere to|refer to)\s+|required reading:\s*)',
    re.I,
)
REF = re.compile(r'\[[^\]]*\]\(\s*<?([^)>]+?\.md)(?:#[^)>]*)?>?\s*\)|'
                 r'`([^`]+?\.md)`|(?<![\w:/<>.-])([.\w/-]+\.md)\b', re.I)
CONDITION = re.compile(
    r'\b(?:if|when|unless|only for|before (?:engineering|maintenance|modifying|changing|'
    r'editing|starting another|applying|undo|recovery)|on demand|as needed|as applicable|'
    r'for (?:an? )?(?:existing|recovery|installation|undo|maintenance|resum(?:e|ing)))\b', re.I,
)


def directives(text):
    """Only follow imperative sentences. Leave uncertain branches to a human."""
    fence = None
    for number, line in enumerate(text.splitlines(), 1):
        marker = line.strip()[:3]
        if marker in ('~~~', '```'):
            if not fence:
                fence = marker
            elif marker == fence:
                fence = None
            continue
        if fence or len(line) > 2048 or not READ.match(line):
            continue
        body = READ.sub('', line, count=1)
        if re.match(r'(?:applicable|relevant|this guide|its|their|the resulting|the generated)\b', body, re.I):
            continue
        sentence = re.split(r'[.!?](?:\s|$)|;', body, maxsplit=1)[0]
        # Conditions in paths (e.g. docs/when.md) do not qualify the directive.
        if CONDITION.search(REF.sub(' ', sentence)):
            continue
        for match in REF.finditer(sentence):
            value = unquote(next(v for v in match.groups() if v)).strip()
            if value.lower().endswith('.md') and ':' not in value and not value.startswith(('/', '~', '\\')):
                yield number, value


def discover(project, problems):
    queue = deque([(project, 0)])
    count = 0
    for _ in range(MAX_DIRS):
        if not queue:
            return
        folder, depth = queue.popleft()
        try:
            with os.scandir(guarded(folder)) as entries:
                names = sorted(e.name for e in islice(entries, MAX_ENTRIES-count+1))
            count += len(names)
            if count > MAX_ENTRIES:
                problems.add('entry limit')
                return
            for name in ('AGENTS.override.md', 'AGENTS.md', 'TASKER.md'):
                if name in names:
                    path = guarded(folder/name)
                    if path.is_file() and path.stat().st_size:
                        yield path
                        break
            for name in names:
                if name.lower() in SKIP or name.startswith('.codex-detox-'):
                    continue
                path = folder/name
                if name == 'SKILL.md' and path.parent.parent != project/'.agents/skills':
                    if guarded(path).is_file():
                        yield path
                if name == 'plugin.json' and folder.name == '.codex-plugin' and guarded(path).is_file():
                    yield path
                if path.is_symlink():
                    continue
                if guarded(path).is_dir():
                    if depth < MAX_DEPTH:
                        queue.append((path, depth+1))
                    else:
                        problems.add('depth limit')
        except (OSError, ValueError):
            problems.add('inaccessible or linked path')
    if queue:
        problems.add('directory limit')


def route_inventory(project, finding):
    rows, problems, cache = [], set(), {}
    budget = 4 * 1024 * 1024

    def inspect(path):
        nonlocal budget
        if path in cache:
            return cache[path]
        if len(cache) >= MAX_FILES or budget <= 0:
            problems.add('document budget')
            return None
        cache[path] = None
        try:
            if not guarded(path).is_file() or path.stat().st_nlink != 1:
                raise ValueError()
            data = read_bytes(path, min(MAX_BYTES, budget))
            budget -= len(data)
            text = data.decode('utf-8-sig')
            cache[path] = (len(data), len(text), list(islice(directives(text), 129)),
                           bool(re.search(r'(?im)^\s*(?:always |must )?run\s+', text)))
        except (OSError, ValueError):
            problems.add('missing, linked, unreadable or oversized document')
        return cache[path]

    for index, root in enumerate(discover(project, problems)):
        if index >= 32:
            problems.add('entry point limit')
            break
        if root.name == 'SKILL.md':
            item = inspect(root)
            if item:
                size, chars = item[:2]
                detail = (f'{size} bytes, {chars} characters, ~{(chars+3)//4} tokens (characters / 4). '
                          'Stored skill only. Check activation, related help and overlapping instructions. No automatic moves.')
                rows.append(finding('Skills', 'Nested skill', detail, root))
            continue
        if root.name == 'plugin.json':
            rows.extend(plugin_findings(root, project, finding, problems))
            continue
        seen, queue, entries = set(), deque([(root, 'entry')]), []
        dynamic = False
        while queue:
            path, source = queue.popleft()
            if path in seen:
                continue
            seen.add(path)
            item = inspect(path)
            if not item:
                continue
            size, chars, refs, command = item
            dynamic |= command
            entries.append((size, chars, path.relative_to(project), source))
            if len(refs) > 128:
                problems.add('reference limit')
            for line, target in refs[:128]:
                dest = Path(os.path.abspath(path.parent/target))
                if not dest.is_relative_to(project) or any(
                        p.lower() in SKIP or p.startswith('.codex-detox-') for p in dest.relative_to(project).parts):
                    problems.add('excluded or external target')
                    continue
                queue.append((dest, f'{path.relative_to(project)}:{line}'))
        if not entries:
            continue
        total = sum(e[0] for e in entries)
        chars = sum(e[1] for e in entries)
        detail = [
            f'{len(entries)} unique files, {total} bytes, {chars} characters, roughly {(chars+3)//4} tokens (characters / 4).',
            'Static read candidates only. Do not add overlapping routes. Actual loading, caching and billing unknown.',
        ]
        if dynamic:
            detail.append('Command output excluded. Measure trusted summaries separately. No commands executed.')
        if total >= 8192 or max(e[0] for e in entries) >= 4096:
            detail.append('Review large required reads. Route maintenance by task and summarize history with freshness checks. Preserve original evidence.')
        for size, length, name, source in sorted(entries, reverse=True)[:12]:
            detail.append(f'{name} — {size} bytes, ~{(length+3)//4} tokens via {source}'[:400])
        if len(entries) > 12:
            detail.append('Showing 12 largest files.')
        rows.append(finding('Memory', 'Instruction reading cost' if root.parent == project else
                            'Nested instruction reading cost', '\n'.join(detail), root))
    if problems:
        rows.append(finding('Memory', 'Partial instruction coverage', ', '.join(sorted(problems)), project))
    return rows
