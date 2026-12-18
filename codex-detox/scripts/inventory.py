"""Inspect scoped evidence and compare complete skill bundles."""
import os
import re
import stat
import subprocess
import tomllib
from contextlib import contextmanager
from itertools import product
from urllib.parse import unquote

from routes import route_inventory
from core import CONFIG, PERSONAL, digest, guarded, read_bytes, now, file_identity, require_bound, require_equal


def ancestry(project):
    chain = [project, *project.parents]
    for index, folder in enumerate(chain):
        if (folder / '.git').exists():
            return list(reversed(chain[:index + 1]))
    return [project]


def git_checked(root, *args, allowed=(0,)):
    env = {k:v for k,v in os.environ.items() if not k.startswith('GIT_')}
    result=subprocess.run(['git','--no-optional-locks','--literal-pathspecs','-C',str(root),*args],
                          env=env,capture_output=True,timeout=10)
    require_equal(result.returncode in allowed,True,'Git verification failed; keep skill for manual review')
    return result


def ownership(path):
    root = next((p for p in path.parents if (p / '.git').exists()), None)
    if root is None:
        return '', None
    try:
        relative = path.relative_to(root).as_posix()
        index = git_checked(root, 'ls-files', '--cached', '-z', '--', relative)
        if index.stdout:
            return 'Git tracks this skill or index verification failed', None
        head = git_checked(root, 'rev-parse', '--verify', '-q', 'HEAD',allowed=(0,1))
        if head.returncode == 0:
            tree = git_checked(root, 'ls-tree', '-z', 'HEAD', '--', relative)
            if tree.stdout:
                return 'HEAD contains this skill or history verification failed', None
        else:
            require_equal(head.returncode,1,'Git history unavailable')
        metadata = git_checked(root, 'rev-parse', '--absolute-git-dir')
        return '', guarded(os.fsdecode(metadata.stdout.rstrip(b'\r\n')))
    except (OSError, ValueError, subprocess.TimeoutExpired):
        return 'Git ownership unavailable; automatic move refused', None


def bundle(folder, legacy=False):
    """Read current bundles or decode established legacy single-file fingerprints."""
    if legacy:
        require_equal(set(folder.iterdir()),{folder/'SKILL.md'},'Legacy receipt only supports a single SKILL.md')
        return dict(fingerprint=digest([read_bytes(folder/'SKILL.md').hex(),stat.S_IMODE((folder/'SKILL.md').stat().st_mode)]))
    text = read_bytes(folder / 'SKILL.md').decode('utf-8-sig')
    header = re.match(r'\A---\r?\n(.*?)\r?\n---(?:\r?\n|$)', text, re.S)
    name = header and re.search(r'^name:\s*[\x27\"]?([a-z0-9-]+)[\x27\"]?\s*$', header[1], re.M)
    if not name:
        raise ValueError(f'Invalid skill frontmatter: {folder}')
    manifest, stack, total = {}, [folder], 0
    while stack:
        path = guarded(stack.pop())
        info = path.lstat()
        relative = path.relative_to(folder).as_posix()
        require_bound(len(manifest),4095,f'Bundle exceeds 4096 entries: {folder}')
        require_bound(len(path.relative_to(folder).parts),64,f'Bundle exceeds depth64: {folder}')
        if path.name == '.git':
            raise ValueError(f'Incomplete or embedded bundle: {path}')
        mode = stat.S_IMODE(info.st_mode)
        if stat.S_ISDIR(info.st_mode):
            manifest[relative] = ['directory', mode]
            stack.extend(sorted(path.iterdir(), reverse=True))
        elif stat.S_ISREG(info.st_mode):
            total += info.st_size
            require_bound(total,33554432,'Bundle exceeds 32 MiB')
            identity=file_identity(path,33554432)
            manifest[relative] = [identity['sha256'], mode]
        else:
            raise ValueError(f'Special or hard-linked bundle entry: {path}')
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


def skill_inventory(project, run):
    copies, rows, names, stored = [], [], {}, {}
    roots = [PERSONAL, *(p / '.agents/skills' for p in ancestry(project))]
    for root in dict.fromkeys(roots):
        folders = []
        with inventory_errors(rows, 'Skills', 'Incomplete inventory', root):
            root = guarded(root)
            if root.is_dir():
                folders = sorted(root.iterdir())
        for folder in folders:
            present = False
            with inventory_errors(rows, 'Skills', 'Manual review', folder):
                folder = guarded(folder)
                present = (folder / 'SKILL.md').exists()
            if not present:
                continue
            with inventory_errors(rows, 'Skills', 'Manual review', folder):
                entry = bundle(folder)
                copies.append((folder, entry))
                names.setdefault(entry['name'], []).append((folder, entry))
                stored.setdefault((folder.parent, entry['name'], entry['fingerprint']), folder)
    skill_rows, actions = compare_skills(project, run, copies, names, stored)
    rows.extend(skill_rows)
    return rows, actions


def compare_skills(project, run, copies, names, stored):
    rows, actions = [], {}
    for folder, entry in copies:
        detail = (
            f'Stored skill: {folder}\n'
            'Loaded state, use history, category and context impact: unknown.'
        )
        for other, value in names[entry['name']]:
            if other == folder:
                continue
            original = entry['manifest']
            comparison = value['manifest']
            changed = sorted(
                key for key in original.keys() | comparison.keys()
                if original.get(key) != comparison.get(key)
            )
            detail += '\nBundle differences: ' + (
                ', '.join(changed[:40]) if changed else f'none versus {other}'
            )
        row = finding('Skills', entry['name'], detail, folder)
        retained = stored.get((PERSONAL, entry['name'], entry['fingerprint']))
        action = archive_candidate(project, run, folder, entry, retained, row)
        if action:
            actions[row['id']] = action
        rows.append(row)
    return rows, actions


def archive_candidate(project, run, folder, entry, retained, row):
    reason, meta = ownership(folder)
    if reason:
        row['detail'] += '\n' + reason
    if not retained or reason:
        return None
    if folder.parent != project / '.agents/skills':
        return None
    if folder.parent == PERSONAL:
        return None
    if entry['name'] == 'codex-detox':
        return None
    base = meta / 'codex-detox-backups' if meta else project / '.codex-detox-backups'
    action = dict(
        source=str(folder),
        backup=str(base / run / folder.name),
        keep=str(retained),
        fingerprint=entry['fingerprint'],
    )
    row.update(
        id=digest(action),
        actions=['Archive project copy', 'Keep'],
        detail=row['detail'] + f'\nRetain {retained}; preview path-dependent effects before archive.',
    )
    return action


def instruction_lines(file, text, rules):
    rows = []
    for number, line in enumerate(text.splitlines(), 1):
        clean = line.strip().removeprefix('- ').strip()
        location = f'{file}:{number}'
        if len(clean) >= 25 and not clean.startswith(('#', '```', '|')):
            rules.setdefault(clean, []).append(location)
        targets = re.findall(r'\]\(([^)]+)\)', line)
        for target in targets:
            link = target.strip()
            if (link[:1], link[-1:]) == ('<', '>'):
                link = link[1:-1]
            if re.match(r'[a-zA-Z]+:|#|/', link):
                continue
            destination = file.parent / unquote(link.split('#')[0])
            if destination.exists():
                continue
            rows.append(
                finding(
                    'Memory',
                    'Missing route target',
                    f'{location} → {target}',
                    location,
                )
            )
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
            configuration = tomllib.loads(read_bytes(file).decode())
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
