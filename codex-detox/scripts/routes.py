"""Bounded offline estimates for explicit local reading instructions."""
from collections import deque
from itertools import islice
from pathlib import Path
from urllib.parse import unquote
import os
import stat
import re

from core import guarded, read_bytes
from plugin_audit import plugin_findings
from output_audit import ordinary, cli_findings, run_finding, saved_run, state_profile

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
REF = re.compile(r'\[[^\]]*\]\(\s*<?([^)>]+?\.md)(?:#[^)>\s]*)?>?'
                 r"""(?:\s+(?:"[^"]*"|'[^']*'|\([^)]*\)))?\s*\)|"""
                 r'`([^`]+?\.md)`|(?<![\w:/<>.-])([.\w/-]+\.md)\b', re.I)
CONDITION = re.compile(
    r'\b(?:if|when|unless|only for|before (?:engineering|maintenance|modifying|changing|'
    r'editing|starting another|applying|undo|recovery)|on demand|as needed|as applicable|'
    r'for (?:an? )?(?:existing|recovery|installation|undo|maintenance|resum(?:e|ing)))\b', re.I,
)


# Treat uncertain branches as candidates, never as routine dependencies.
VERB = re.compile(r'\b(?:read|load|review|consult|open|follow|use|see|check|refer to|adhere to)\s+', re.I)
PREFIX = re.compile(r'^(?:if|when|unless|for|before|after|on|during|once|while|only)\b', re.I)
LIMITED = re.compile(r'\b(?:only when|only if|only for|as required|where applicable|'
                     r'optionally|for (?:human controls|maintained files|historical builds|specialized|selected|software|UI|screens|deployments?|observed defects|quality commands|maintenance))\b', re.I)
PURPOSE = re.compile(
    r'^\s+for (?:human prompts|(?:actual |supported |concrete )?defects|independent review|'
    r'source amendments|fresh interpretation|final step \d+|maintained routes)\b', re.I)
INDIRECT = re.compile(r"\b(?:(?:job|run)[’']s|supplied|before|after|selected|generated|applicable|relevant|their|its)\s+$", re.I)


# Section scope survives nested headings, but ends at the next peer heading.
OPTIONAL = re.compile(
    r'^(?:\d+[.)]\s*)?(?:if|when|optional|conditional|debug|troubleshoot\w*|recover\w*|save and recover|recovery|lessons?|'
    r'maintain\w*|maintenance|install\w*|deploy\w*|archive|learn only|record and apply decisions|for (?:review|debug|maintenance))\b', re.I)
MIXED = re.compile(r'(?:\band|\bor|,)\s+(?:maintain\w*|maintenance|recover\w*|archive\w*|verify|deploy\w*)\b', re.I)
SPECIAL_READ = re.compile(r'\b(?:maintenance|maintained files|file map|recovery|historical|build[ _-]verification|archives?)\b', re.I)
READ_COLUMN = re.compile(r'(?:read|follow|consult|load|required reading|guide|instructions?)', re.I)


def table_cells(line):
    return [cell.strip().strip('*_ ') for cell in re.split(r'(?<!\\)\|', line.strip('|'))]


def prose(text, outputs=None, problems=None):
    """Attach scope to ordinary lines. Only inspect routing columns of Markdown tables."""
    fence = None
    headings = {}
    header = columns = None
    output_columns = []
    for number, raw in enumerate(text.splitlines(), 1):
        line = raw.strip()
        marker = line[:3]
        if marker in ('~~~', '```'):
            if not fence:
                fence = marker
            elif marker == fence:
                fence = None
            header = columns = None
            yield number, '', False
            continue
        if fence:
            continue
        if len(raw) > 2048:
            # Keep only complete sentences within the parser budget. Never
            # interpret a truncated filename, table cell or link as a read.
            if problems is not None:
                problems.add('long instruction line')
            prefix = raw[:2049]
            stop = max((m.end() for m in re.finditer(r'[.!?](?=\s)', prefix)), default=0)
            line = prefix[:stop].strip() if '|' not in raw else ''

        heading = re.match(r'^(#{1,6})\s+(.+)', line)
        if heading:
            level = len(heading[1])
            headings = {k:v for k,v in headings.items() if k < level}
            headings[level] = (bool(OPTIONAL.match(heading[2])), bool(MIXED.search(heading[2])))
            line = ''
        if '|' in line:
            cells = table_cells(line)
            if header and len(header) == len(cells) and all(re.fullmatch(r':?-+:?', c) for c in cells):
                columns = [i for i,c in enumerate(header) if READ_COLUMN.fullmatch(c)]
                output_columns = [i for i,c in enumerate(header)
                                  if re.match(r'^(?:save under|outputs?|results?|deliverables?)\b', c, re.I)]
                continue
            if columns is not None:
                if outputs is not None and columns:
                    for i in output_columns:
                        if i < len(cells) and len(outputs) < 128:
                            outputs.update(re.findall(r'(?<![\w/.-])[\w-]+\.md\b', cells[i], re.I))
                for i in columns:
                    if i < len(cells) and '.md' in cells[i].lower():
                        yield number, 'Read ' + cells[i], True
                continue
            header = cells
        else:
            header = columns = None
        # Mixed sections can contain mandatory reads alongside occasional ones.
        scoped = any(optional for optional, _ in headings.values())
        mixed = any(flag for _, flag in headings.values())
        yield number, line, scoped or ('mixed' if mixed else False)


def sentences(text, outputs=None):
    """Split prose outside fences, retaining the first line of simple wrapped commands."""
    pending = None
    for number, line, scoped in prose(text, outputs):
        if pending and (pending[0]+1 != number or pending[2] != scoped):
            pending = None
        if not line:
            pending = None
            continue
        if pending:
            start, previous, _ = pending
            pending = None
            if not re.match(r'^\s*(?:#|[-*+] |\d+[.)] )', line):
                line = previous + ' ' + line.strip()
                number = start
        line = re.sub(r'^\s*(?:(?:[-*+]|\d+[.)])\s+)?', '', line)
        for part in re.split(r'[.!?](?:\s+|$)|;\s*', line):
            if part:
                yield number, part.strip(), scoped
        if len(line) <= 1024 and re.search(r'(?:,|\b(?:read|load|follow|consult|review|use))$', line, re.I):
            pending = number, line, scoped


NEGATION = re.compile(r"\b(?:never|avoid|do not|don't|must not|skip)\b", re.I)
INSTRUCTION_BREAK = re.compile(
    r"(?:,\s*(?:(?:but|and)\s+)?|\bbut\s+|\band\s+(?=never|avoid|do not|don't|must not|skip))"
    r"(?=(?:you\s+)?(?:never|avoid|do not|don't|must|skip|always|read|load|review|consult|open|follow|use|see)\b)", re.I)


def references(text, outputs=None):
    """Yield line, relative path and conditional and explicit-link flags without disclosing source prose."""
    for number, sentence, scoped in sentences(text, outputs):
        if '.md' not in sentence.lower():
            continue
        # Mask references without shifting offsets. Never split inside link labels.
        plain = REF.sub(lambda m: '_' * len(m[0]), sentence)
        negative = NEGATION.search(plain)
        clauses = [sentence]
        if negative:
            start = 0
            clauses = []
            for separator in INSTRUCTION_BREAK.finditer(plain):
                if VERB.search(plain,start,separator.start()) or NEGATION.search(plain,start,separator.start()):
                    clauses.append(sentence[start:separator.start()])
                    start = separator.end()
            clauses.append(sentence[start:])
        elif READ.match(sentence) or re.match(r'use ', sentence, re.I):
            clauses = re.split(r',\s+(?=(?:read|use|follow|consult|review)\s+)', sentence, flags=re.I)
        for clause in clauses:
            if negative and NEGATION.search(REF.sub(' ',clause)):
                continue
            for origin, path, conditional, linked in clause_refs(number, clause):
                special = scoped == 'mixed' and bool(SPECIAL_READ.search(clause))
                yield origin, path, conditional or scoped is True or special or bool(negative and PREFIX.match(sentence)), linked


def clause_refs(number, clause):
    command = READ.match(clause) or re.match(r'(?:use|see)\s+', clause, re.I)
    prefixed = PREFIX.match(clause)
    if not command and prefixed:
        command = VERB.search(clause)
    if not command:
        return
    body = clause[command.end():]
    # Indirect routing belongs to the intermediary guide. Avoid promoting its dependencies.
    if re.search(r'\bthrough\s+\S+\.md\b', body, re.I):
        return
    if re.match(r'(?:applicable|relevant|this guide|its|their|the resulting|the generated)\b', body, re.I):
        return
    if re.match(r'use ', clause, re.I) and not REF.match(body):
        return
    plain = REF.sub(' ', clause)
    conditional = bool(prefixed or CONDITION.search(plain) or LIMITED.search(plain)
                       or re.match(r'see\s', clause, re.I))
    for match in REF.finditer(body):
        before = body[:match.start()]
        if INDIRECT.search(before) or re.search(r'\b(?:write|record|save|create|generate|update)\b', before, re.I):
            continue
        value = unquote(next(v for v in match.groups() if v)).strip()
        if value.lower().endswith('.md') and ':' not in value and not value.startswith(('/', '~', '\\')):
            yield number, value, conditional or bool(PURPOSE.match(body[match.end():])), bool(match[1])


def directives(text):
    for number, value, conditional, _ in references(text):
        if not conditional:
            yield number, value


def job_records(folder):
    """Only a marked job can classify its own History subtree as evidence."""
    if folder.parent.name.casefold() != 'jobs':
        return None
    work, ledger = folder/'WORK.md', folder/'decision.md'
    if ordinary(work) and ordinary(ledger):
        return work.stat().st_size, ledger.stat().st_size
    return None


def evidence_path(project, path):
    """Recognize only known evidence locations below a marked Markdown job."""
    parts = path.relative_to(project).parts
    for i, name in enumerate(parts):
        scope = name.casefold()
        snapshot = scope == 'review' and len(parts) >= i+3 and parts[i+2].casefold() == 'context'
        if scope in ('history', 'evidence', 'inputs') or snapshot:
            job = project.joinpath(*parts[:i])
            if job_records(job):
                return job.joinpath(*parts[i:i+(3 if snapshot else 1)])
    return None


def readable_name(name):
    """Do not pass OS surrogate escapes into human-readable reports."""
    return not re.search(r'[\ud800-\udfff]', name)


def discover(project, problems, sources, states, jobs, skipped):
    queue = deque([(project, 0)])
    count = 0
    for _ in range(MAX_DIRS):
        if not queue:
            return
        folder, depth = queue.popleft()
        try:
            if saved_run(folder, project):
                states[folder/'state.json'] = (folder/'state.json').stat().st_size
                continue
            records = job_records(folder)
            if records:
                jobs[folder] = records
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
                if not readable_name(name):
                    problems.add('non-UTF-8 path skipped')
                    continue
                if name.lower() in SKIP or name.startswith('.codex-detox-'):
                    continue
                path = folder/name
                if (name.endswith('.py') and not name.startswith('test_')
                        and (folder == project or folder.name in ('scripts', 'cli', 'bin') or name in ('cli.py', '__main__.py'))):
                    if len(sources) < 32:
                        sources.append(path)
                    else:
                        problems.add('CLI source count limit')
                if name == 'SKILL.md' and path.parent.parent != project/'.agents/skills':
                    if guarded(path).is_file():
                        yield path
                if name == 'plugin.json' and folder.name == '.codex-plugin' and guarded(path).is_file():
                    yield path
                if path.is_symlink():
                    continue
                if guarded(path).is_dir():
                    evidence = evidence_path(project, path)
                    if evidence:
                        skipped.add(evidence)
                        continue
                    if depth < MAX_DEPTH:
                        queue.append((path, depth+1))
                    else:
                        problems.add('depth limit')
        except (OSError, ValueError):
            problems.add('inaccessible or linked path')
    if queue:
        problems.add('directory limit')


def route_inventory(project, finding, profile_state=False):
    rows, problems, cache = [], set(), {}
    budget = 4 * 1024 * 1024
    historical_links = set()
    generated, ambiguous, skipped = set(), set(), set()
    jobs = {}
    declared = set()
    indirect = set()

    def inspect(path):
        nonlocal budget
        # Check the resolved destination, including root-relative redirects.
        try:
            for ancestor in path.parents:
                if ancestor == project:
                    break
                if saved_run(ancestor, project):
                    states[ancestor/'state.json'] = (ancestor/'state.json').stat().st_size
                    return None
        except (OSError, ValueError):
            problems.add('inaccessible or linked path')
            return None
        if path in cache:
            return cache[path]
        if len(cache) >= MAX_FILES or budget <= 0:
            problems.add('document budget')
            return None
        cache[path] = None
        try:
            before = guarded(path).stat()
            if not stat.S_ISREG(before.st_mode) or before.st_nlink != 1:
                raise ValueError()
            size = before.st_size
            # Reserve even the overrun probe. Failed reads retain their charge.
            if size > MAX_BYTES or size + 1 > budget:
                raise ValueError()
            budget -= size + 1
            data = read_bytes(path, size)
            budget += 1
            after = path.stat()
            if (len(data) != size or not os.path.samestat(before, after)
                    or after.st_nlink != 1 or after.st_size != size or after.st_mtime_ns != before.st_mtime_ns):
                raise ValueError()
            text = data.decode('utf-8-sig')
            # Explicit Markdown links always retain document-relative semantics.
            root_map = path.name.lower() == 'files.md' or re.search(
                r'(?im)^paths (?:are relative to|start at) (?:the )?(?:project|tasker) root\b', text)
            # Check links on any prose line, including wrapped lists with no reading verb.
            # Never open the destination or include external names in findings.
            for line, content, _ in prose(text, problems=problems):
                for ref in REF.finditer(content):
                    if not ref[1]:
                        continue
                    target = unquote(ref[1]).replace(chr(92), '/')
                    if '://' in target or not re.search(r'(?:^|/)(?:runs?|history|archives?|snapshots?)/', target, re.I):
                        continue
                    dest = Path(os.path.abspath(path.parent/target))
                    if not dest.is_relative_to(project):
                        historical_links.add((path, line))
            outputs = set()
            refs = list(islice(references(text, outputs), 129))
            if path.parent == project:
                declared.update(outputs)
            cache[path] = (len(data), len(text), refs, bool(root_map),
                           bool(re.search(r'(?im)^\s*(?:always |must )?run\s+', text)))
        except (OSError, ValueError):
            problems.add('missing, linked, unreadable or oversized document')
        return cache[path]

    sources, states = [], {}
    for index, root in enumerate(discover(project, problems, sources, states, jobs, skipped)):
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
        # Finish the routine closure first. Branches inherit ancestors but never siblings.
        def expand(first, inherited):
            seen, queue, entries, options = set(inherited), deque([first]), [], []
            dynamic = False
            while queue:
                path, source = queue.popleft()
                if path in seen:
                    continue
                seen.add(path)
                item = inspect(path)
                if not item:
                    continue
                size, chars, refs, root_map, command = item
                dynamic |= command
                entries.append((size, chars, path.relative_to(project), source))
                if len(refs) > 128:
                    problems.add('reference limit')
                for line, target, optional, linked in refs[:128]:
                    dest = Path(os.path.abspath(path.parent/target))
                    if not dest.is_relative_to(project) or any(
                            p.lower() in SKIP or p.startswith('.codex-detox-') for p in dest.relative_to(project).parts):
                        problems.add('excluded or external target')
                        continue
                    origin = f'{path.relative_to(project)}:{line}'
                    try:
                        evidence = evidence_path(project, dest)
                        if evidence:
                            skipped.add(evidence)
                            continue
                        if not guarded(dest).exists():
                            if (target in declared or re.search(r'<(?:job|label|run)>', target, re.I)
                                    or (target == 'WORK.md' and guarded(project/'Jobs').is_dir())):
                                generated.add(origin)
                                continue
                            # Report likely project-relative paths without silently redirecting links.
                            if path.parent != project and '..' not in Path(target).parts and guarded(project/target).is_file():
                                if root_map and not linked:
                                    dest = project/target
                                    evidence = evidence_path(project, dest)
                                    if evidence:
                                        skipped.add(evidence)
                                        continue
                                else:
                                    ambiguous.add(origin)
                    except (OSError, ValueError):
                        problems.add('inaccessible or linked path')
                        continue
                    edge = (dest, origin)
                    if optional:
                        if inherited:
                            indirect.add(origin)
                        options.append(edge)
                    else:
                        queue.append(edge)
            return entries, options, dynamic

        entries, options, dynamic = expand((root, 'entry'), set())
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
        # Each candidate total includes its required descendants and prior route once.
        base = frozenset(project/e[2] for e in entries)
        pending = deque((edge, base, chars, ()) for edge in options)
        branches, visited = [], set()
        while pending:
            edge, inherited, previous, chain = pending.popleft()
            dest, source = edge
            if dest in inherited or (dest, inherited) in visited:
                continue
            if len(visited) >= 32:
                problems.add('conditional route limit')
                break
            visited.add((dest, inherited))
            extra, children, commands = expand(edge, inherited)
            if not extra:
                continue
            added = sum(e[1] for e in extra)
            cost = previous + added
            steps = chain + (str(dest.relative_to(project)),)
            via = ' → '.join(steps)
            members = ', '.join(f'{name} via {origin}' for _, _, name, origin in extra[1:])
            summary = (f'{via} via {source} — {len(extra)} additional file(s), +{added} characters, '
                       f'~{(cost+3)//4} tokens including ancestors.')
            if members:
                summary += ' Includes ' + members
            if len(steps) > 1:
                summary += ' Check whether this nested read is needed on the parent route.'
            if commands:
                summary += ' Command output excluded.'
            branches.append((len(steps), cost, summary[:650]))
            included = inherited.union(project/e[2] for e in extra)
            pending.extend((child, included, cost, steps) for child in children)
        if branches:
            notes = ['Possible paths, not routine reads. Each includes the base once. '
                     'Do not sum paths. Check conditions at the cited lines. Estimates use characters / 4.']
            # Keep direct choices visible before expensive combinations of nested paths.
            ordered = sorted(branches, key=lambda row: (row[0] != 1, -row[1]))
            notes.extend(line for _, _, line in ordered[:12])
            if len(branches) > 12:
                notes.append('Showing 12 largest conditional paths.' if all(x[0] == 1 for x in branches)
                             else 'Showing 12 paths, direct choices first.')
            rows.append(finding('Memory', 'Conditional reading paths', '\n'.join(notes), root))
    if historical_links:
        locations = ', '.join(f'{file.relative_to(project)}:{line}' for file, line in sorted(historical_links)[:12])
        rows.append(finding('Memory', 'External historical references',
                            f'{len(historical_links)} source lines link outside this project into run or archive paths. '
                            f'Check availability and version binding before relocation. Targets unread. See {locations}', project))
    if indirect:
        rows.append(finding('Memory', 'Nested conditional reads',
                            'Recheck these downstream triggers before loading extra guides. '
                            'Count each shared guide once per path. See ' + ', '.join(sorted(indirect)[:12]), project))
    if jobs or skipped:
        histories = sum(p.name.casefold() == 'history' for p in skipped)
        rows.append(finding('Memory', 'Markdown job records',
                            f'{len(jobs)} jobs. WORK.md totals {sum(a for a, _ in jobs.values())} bytes. '
                            f'Decision ledgers total {sum(b for _, b in jobs.values())} bytes. '
                            f'Excluded {histories} History folders and {len(skipped)-histories} input, evidence or review context folders. '
                            'Target a snapshot directly to audit it. '
                            'Measure List summaries separately from Resume. Reuse retained decisions only on verified matches. '
                            'Sizes alone do not establish token use.', project))
    for title, locations in [('Generated job references', generated), ('Check project-relative paths', ambiguous)]:
        if locations:
            rows.append(finding('Memory', title, 'Check scope at ' + ', '.join(sorted(locations)[:12]), project))
    if states:
        rows.append(run_finding(project, states.values(), finding))
        if profile_state:
            rows.append(state_profile(project, states, finding, problems))
    rows.extend(cli_findings(sources, finding, problems))
    if problems:
        rows.append(finding('Memory', 'Partial instruction coverage', ', '.join(sorted(problems)), project))
    return rows
