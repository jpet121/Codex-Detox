"""Inspect scoped evidence and compare complete skill bundles."""
import hashlib
import os
import re
import stat
import subprocess
import tomllib
from contextlib import contextmanager
from itertools import product, combinations, islice
from pathlib import Path
from urllib.parse import unquote

from routes import route_inventory, readable_name, SKIP
from core import CONFIG, PERSONAL, digest, guarded, read_bytes, now, file_identity, require_bound, require_equal


def ancestry(project):
    chain = [project, *project.parents]
    for index, folder in enumerate(chain):
        if (folder / '.git').exists():
            return list(reversed(chain[:index + 1]))
    return [project]


def git_checked(root, *args, allowed=(0,)):
    env = {k:v for k,v in os.environ.items() if not k.startswith('GIT_')}
    result=subprocess.run(['git','-c','core.fsmonitor=false','--no-optional-locks','--literal-pathspecs','-C',str(root),*args],
                          env=env,capture_output=True,timeout=10)
    require_equal(result.returncode in allowed,True,'Git verification failed; keep skill for manual review')
    return result


def scan_ownership(paths):
    """Query sibling skills together. Never reuse the results across operations."""
    groups, results = {}, {}
    for path in paths:
        parent = path.parent
        if parent not in groups:
            root = next((p for p in path.parents if (p / '.git').exists()), None)
            groups[parent] = root, []
        groups[parent][1].append(path)
    for parent, (root, folders) in groups.items():
        if root is None:
            results.update(dict.fromkeys(folders, ('', None)))
            continue
        # Bound the command line on Windows, including quotes and UTF-16.
        batch, size = [], 0
        for folder in folders:
            length = len(folder.relative_to(root).as_posix().encode('utf-16-le', 'surrogatepass')) + 8
            if batch and size + length > 48000:
                results.update(ownership_batch(root, batch))
                batch, size = [], 0
            batch.append(folder)
            size += length
        results.update(ownership_batch(root, batch))
    return results


def ownership_batch(root, folders):
    relative = [folder.relative_to(root).as_posix() for folder in folders]
    depth = len(folders[0].relative_to(root).parts)
    def members(*command):
        raw = git_checked(root, *command, '--', *relative).stdout
        # Git always separates components with '/', including on Windows.
        names = set()
        for item in raw.split(b'\0'):
            if item:
                parts = os.fsdecode(item).split('/')
                require_equal(len(parts) >= depth, True, 'Unexpected Git path')
                names.add(root.joinpath(*parts[:depth]))
        require_equal(names.issubset(folders), True, 'Unmapped Git path')
        return names
    try:
        index = members('ls-files', '--cached', '-z')
        head = git_checked(root, 'rev-parse', '--verify', '-q', 'HEAD', allowed=(0,1))
        tree = members('ls-tree', '--name-only', '-z', 'HEAD') if head.returncode == 0 else set()
        metadata = git_checked(root, 'rev-parse', '--absolute-git-dir')
        directory = guarded(os.fsdecode(metadata.stdout.rstrip(b'\r\n')))
        return {folder: ('Git tracks this skill or index verification failed', None) if folder in index
                else ('HEAD contains this skill or history verification failed', None) if folder in tree
                else ('', directory) for folder in folders}
    except (OSError, ValueError, subprocess.TimeoutExpired):
        return dict.fromkeys(folders, ('Git ownership unavailable; automatic move refused', None))


def ownership(path):
    return scan_ownership([path])[path]


def git_metadata(path):
    if path.name.casefold() != '.git':
        return False
    metadata = path.parent/'.git'
    return path.name == '.git' or (metadata.exists() and path.exists() and metadata.samefile(path))


def bundle(folder, legacy=False):
    """Read current bundles or decode established legacy single-file fingerprints."""
    if legacy:
        require_equal(set(folder.iterdir()),{folder/'SKILL.md'},'Legacy receipt only supports a single SKILL.md')
        return dict(fingerprint=digest([read_bytes(folder/'SKILL.md').hex(),stat.S_IMODE((folder/'SKILL.md').stat().st_mode)]))
    entry = read_bytes(folder / 'SKILL.md')
    text = entry.decode('utf-8-sig')
    header = re.match(r'\A---\r?\n(.*?)\r?\n---(?:\r?\n|$)', text, re.S)
    name = header and re.search(r'^name:\s*[\x27\"]?([a-z0-9-]+)[\x27\"]?\s*$', header[1], re.M)
    if not name:
        raise ValueError(f'Invalid skill frontmatter: {folder}')
    manifest, stack, total = {}, [folder], 0
    declaration_hash = None
    while stack:
        path = guarded(stack.pop())
        if not readable_name(path.name):
            raise ValueError('Incomplete bundle: non-UTF-8 name')
        info = path.lstat()
        relative = path.relative_to(folder).as_posix()
        require_bound(len(manifest),4095,f'Bundle exceeds 4096 entries: {folder}')
        require_bound(len(path.relative_to(folder).parts),64,f'Bundle exceeds depth64: {folder}')
        if git_metadata(path):
            raise ValueError(f'Incomplete or embedded bundle: {path}')
        mode = stat.S_IMODE(info.st_mode)
        if stat.S_ISDIR(info.st_mode):
            manifest[relative] = ['directory', mode]
            remaining = 4096 - len(manifest) - len(stack)
            with os.scandir(path) as entries:
                children = [path / item.name for item in islice(entries, remaining+1)]
            require_bound(len(children), remaining, f'Bundle exceeds 4096 entries: {folder}')
            stack.extend(sorted(children, reverse=True))
        elif stat.S_ISREG(info.st_mode):
            total += info.st_size
            require_bound(total,33554432,'Bundle exceeds 32 MiB')
            identity=file_identity(path,33554432)
            if path == folder / 'SKILL.md':
                declaration_hash = identity['sha256']
            manifest[relative] = [identity['sha256'], mode]
        else:
            raise ValueError(f'Special or hard-linked bundle entry: {path}')
    # Bind the declared name used for protection to the bytes in the manifest.
    require_equal(declaration_hash, hashlib.sha256(entry).hexdigest(),
                  'Skill declaration changed during inspection')
    return {'name':name[1], 'manifest':manifest, 'fingerprint':digest(manifest)}


def finding(area, title, detail, source, **extra):
    return dict(id=digest([area,title,str(source),detail]), area=area, title=title, detail=detail,
                source=str(source), folder=str(source), actions=['Keep','Manual review'],
                origin='local', observed_at=now(), coverage='scoped local paths; host loading/use unknown', **extra)


@contextmanager
def inventory_errors(rows, area, title, source, detail=None):
    try:
        yield
    except (ValueError, OSError) as exc:
        rows.append(finding(area, title, str(exc) if detail is None else detail, source))


def recovery_folder(path):
    return path.name.casefold().startswith('.codex-detox-recovery-')


def skill_inventory(project, run):
    copies, rows, names, stored = [], [], {}, {}
    roots = [PERSONAL, *(p / '.agents/skills' for p in ancestry(project))]
    for root in dict.fromkeys(roots):
        folders = []
        with inventory_errors(rows, 'Skills', 'Incomplete inventory', root):
            root = guarded(root)
            if root.is_dir():
                folders = sorted(root.iterdir())
                usable = [folder for folder in folders if readable_name(folder.name)]
                if len(usable) != len(folders):
                    rows.append(finding('Skills', 'Incomplete inventory', 'Non-UTF-8 path skipped', root))
                folders = usable
        for folder in folders:
            if recovery_folder(folder):
                continue
            present = False
            with inventory_errors(rows, 'Skills', 'Manual review', folder):
                folder = guarded(folder)
                present = (folder / 'SKILL.md').exists()
            if not present:
                continue
            with inventory_errors(rows, 'Skills', 'Manual review', folder):
                entry = bundle(folder)
                copies.append((folder, entry))
                groups = names.setdefault(entry['name'], {})
                groups.setdefault(entry['fingerprint'], []).append((folder, entry))
                stored.setdefault((folder.parent, entry['name'], entry['fingerprint']), folder)
    skill_rows, actions = compare_skills(project, run, copies, names, stored)
    rows.extend(skill_rows)
    return rows, actions


def differences(left, right):
    return sorted(key for key in left.keys() | right.keys() if left.get(key) != right.get(key))


def comparison_notes(names):
    """Bound inline output across the scan. Larger groups use verified live lookup."""
    remaining = 131072
    notes = {}
    for groups in names.values():
        if len(groups) < 2:
            continue
        representatives = [group[0] for group in groups.values()]
        inline = {folder: [] for folder, _ in representatives}
        if len(groups) <= 12 and remaining > 0:
            for (a, left), (b, right) in combinations(representatives, 2):
                changed = differences(left['manifest'], right['manifest'])
                suffix = f' ({len(changed)-40} omitted)' if len(changed) > 40 else ''
                summary = ', '.join(changed[:40]) + suffix
                for folder, peer in ((a, b), (b, a)):
                    line = f'\nBundle differences versus {peer}: {summary}'
                    remaining -= len(line.encode('utf-8'))
                    inline[folder].append(line)
                if remaining <= 0:
                    break
            if remaining > 0:
                notes.update({folder: ''.join(lines) for folder, lines in inline.items()})
                continue
        for folder, _ in representatives:
            notes[folder] = (f'\n{len(groups)} distinct versions. Compare saved IDs with '
                             'detox.py compare --run RUN --left ID --right ID.')
    return notes


def compare_skills(project, run, copies, names, stored):
    rows, actions = [], {}
    notes = comparison_notes(names)
    owners = scan_ownership(folder for folder, _ in copies)
    for folder, entry in copies:
        detail = (
            f'Stored skill: {folder}\n'
            'Loaded state, use history, category and context impact: unknown.'
        )
        groups = names[entry['name']]
        group = groups[entry['fingerprint']]
        representative = group[0][0]
        if len(group) > 1:
            detail += f'\n{len(group)} identical copies. Representative: {representative}'
        detail += notes.get(folder, '')
        row = finding('Skills', entry['name'], detail, folder, bundle_fingerprint=entry['fingerprint'])
        retained = stored.get((PERSONAL, entry['name'], entry['fingerprint']))
        action = archive_candidate(project, run, folder, entry, retained, row, owners[folder])
        if action:
            actions[row['id']] = action
        rows.append(row)
    return rows, actions


def protected_skill(folder, declared):
    return folder.name.casefold() == 'codex-detox' or declared == 'codex-detox' or recovery_folder(folder)


def archive_destination(project, metadata, run, source):
    base = metadata/'codex-detox-backups' if metadata else project/'.codex-detox-backups'
    return base/run/source.name


def archive_candidate(project, run, folder, entry, retained, row, owner):
    reason, meta = owner
    if reason:
        row['detail'] += '\n' + reason
    if not retained or reason:
        return None
    if folder.parent != project / '.agents/skills':
        return None
    if folder.parent == PERSONAL:
        return None
    if protected_skill(folder, entry['name']):
        return None
    action = dict(
        source=str(folder),
        backup=str(archive_destination(project, meta, run, folder)),
        keep=str(retained),
        fingerprint=entry['fingerprint'],
    )
    row.update(
        id=digest(action),
        actions=['Archive project copy', 'Keep'],
        detail=row['detail'] + f'\nRetain {retained}; preview path-dependent effects before archive.',
    )
    return action


def link_arguments(line, problems=None):
    """Consume each argument once. A malformed suffix never restarts a search."""
    pos = 0
    last_angle = line.rfind('>')
    while True:
        opening = line.find('](', pos)
        if opening < 0:
            return
        start = pos = opening + 2
        depth = 1
        quote = None
        title = None
        angle = False
        started = False
        while pos < len(line):
            char = line[pos]
            if char == '\\':
                pos += 2
                continue
            # A second link opener inside an unfinished argument can join
            # unrelated targets and leak excluded paths in literal diagnostics.
            if (angle and char == '<') or line.startswith('](', pos):
                if problems is not None:
                    problems.append('Ambiguous Markdown destination or title')
                return
            if not started and not char.isspace():
                started = True
                angle = char == '<' and pos < last_angle
            if angle:
                angle = char != '>'
                pos += 1
                continue
            if quote:
                if char == quote:
                    quote = None
            elif char in ('"', "'", '(') and not angle and depth == 1 and pos > start and line[pos-1].isspace():
                title = pos
                quote = ')' if char == '(' else char
            elif char == '(':
                depth += 1
            elif char == ')':
                depth -= 1
                if not depth:
                    if pos > start:
                        literal = line[start:pos]
                        yield literal, line[start:title if title is not None else pos].strip()
                    pos += 1
                    break
            pos += 1
        else:
            if problems is not None:
                problems.append('Unterminated Markdown destination or title')
            return


def instruction_lines(file, text, rules):
    rows = []
    for number, line in enumerate(text.splitlines(), 1):
        clean = line.strip().removeprefix('- ').strip()
        location = f'{file}:{number}'
        if len(clean) >= 25 and not clean.startswith(('#', '```', '|')):
            rules.setdefault(clean, []).append(location)
        problems = []
        targets = link_arguments(line, problems)
        excluded = 0
        for target, link in dict.fromkeys(targets):
            if (link[:1], link[-1:]) == ('<', '>'):
                link = link[1:-1]
            if re.match(r'[a-zA-Z]+:|#|/', link):
                continue
            # Check scope lexically before any stat, including checks for symlinks.
            try:
                decoded = unquote(link.split('#')[0]).replace(chr(92), '/')
                destination = Path(os.path.abspath(file.parent / decoded))
                parts = destination.relative_to(file.parent).parts
                if any(p.lower() in SKIP or p.startswith('.codex-detox-') for p in parts):
                    raise ValueError()
                # Unmatched angle brackets cannot name a Windows file. Keep
                # the literal missing-link diagnostic without probing it.
                if os.name == 'nt' and any(c in destination.name for c in '<>'):
                    guarded(destination.parent)
                elif guarded(destination).exists():
                    continue
            except (ValueError, OSError):
                excluded += 1
                continue
            rows.append(
                finding(
                    'Memory',
                    'Missing route target',
                    f'{location} → {target}',
                    location,
                )
            )
        if problems:
            rows.append(finding('Memory','Incomplete link coverage',
                                f'{location} → {problems[0]}. Check the remaining line manually.',location))
        if excluded:
            # Redacted targets share a location. Publish one stable ID per line.
            detail = f"{location} → {excluded} distinct target{'s' if excluded != 1 else ''} excluded"
            rows.append(finding('Memory', 'Excluded route target', detail, location))
    return rows


def instruction_inventory(project, profile_state=False):
    rows, rules, inspected = [], {}, set()
    folders = dict.fromkeys([CONFIG, *ancestry(project)])
    for folder, name in product(folders, ['AGENTS.override.md', 'AGENTS.md']):
        if folder in inspected:
            continue
        file = folder / name
        with inventory_errors(rows, 'Memory', 'Manual review', file):
            if not guarded(file).is_file() or not file.stat().st_size:
                continue
            text = read_bytes(file).decode('utf-8-sig')
            rows.append(finding(
                'Memory', 'Instruction file',
                'Review scope, facts, conflicts, missing rules and top-folder coverage in Codex.', file))
            rows.extend(instruction_lines(file, text, rules))
        inspected.add(folder)
    for locations in rules.values():
        if len(locations) > 1:
            rows.append(
                finding('Memory', 'Repeated instruction text',
                        '\n'.join(locations)+'\nRepetition alone proves no semantic conflict.', locations[0])
            )
    rows.extend(route_inventory(project, finding, profile_state=profile_state))
    return rows


def connector_inventory(project):
    rows = []
    paths = [CONFIG/'config.toml', *(p/'.codex/config.toml' for p in ancestry(project))]
    for file in dict.fromkeys(paths):
        servers = {}
        with inventory_errors(rows, 'Connectors', 'Configuration requires review', file,
                              detail='Inspect TOML/table types locally; source values omitted.'):
            file = guarded(file)
            if not file.is_file():
                continue
            try:
                configuration = tomllib.loads(read_bytes(file).decode())
            except RecursionError as exc:
                raise ValueError('Excessive TOML nesting') from exc
            value = configuration.get('mcp_servers', {})
            require_equal(isinstance(value, dict), True, 'Expected server table')
            servers = value
        for name, item in servers.items():
            state = 'Declared'
            if not isinstance(item, dict):
                state = 'Invalid server settings'
            elif item.get('enabled') is False:
                state = 'Disabled in configuration'
            rows.append(finding('Connectors', str(name),
                                state+'; live auth/use/permissions/tools/weight unknown. Commands and credentials omitted.', file))
    return rows
