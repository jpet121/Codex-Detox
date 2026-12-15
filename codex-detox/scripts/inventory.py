"""Read scoped evidence; recommend only complete matching project bundles."""
import os
import re
import stat
import subprocess
import tomllib
from pathlib import Path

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
        return '', guarded(Path(os.fsdecode(metadata.stdout.rstrip(b'\r\n'))))
    except (OSError, ValueError, subprocess.TimeoutExpired):
        return 'Git ownership unavailable; automatic move refused', None


def bundle(folder):
    """The manifest encoding also decodes the established whole-bundle v2 format."""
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
    return {'name':name[1], 'text':text, 'manifest':manifest, 'fingerprint':digest(manifest)}


def finding(area, title, detail, source, **extra):
    return dict(id=digest([area,title,str(source),detail]), area=area, title=title, detail=detail,
                source=str(source), folder=str(source), actions=['Keep','Manual review'],
                origin='local', observed_at=now(), coverage='scoped local paths; host loading/use unknown', **extra)


def skill_inventory(project, run):
    copies, rows, actions = [], [], {}
    roots = [PERSONAL, *(p / '.agents/skills' for p in ancestry(project))]
    for root in dict.fromkeys(roots):
        try:
            if not guarded(root).is_dir():
                continue
            for folder in sorted(root.iterdir()):
                try:
                    if guarded(folder).is_dir() and (folder / 'SKILL.md').exists():
                        copies.append((folder, bundle(folder)))
                except (ValueError, OSError, UnicodeError) as exc:
                    rows.append(finding('Skills','Manual review',str(exc),folder))
        except (ValueError, OSError) as exc:
            rows.append(finding('Skills','Incomplete inventory',str(exc),root))
    for folder, entry in copies:
        detail = f'Stored skill: {folder}\nLoaded state, use history, category and context impact: unknown.'
        others = [(p,b) for p,b in copies if p != folder and b['name'] == entry['name']]
        for other, value in others:
            changed = sorted(k for k in entry['manifest'].keys() | value['manifest'].keys() if entry['manifest'].get(k) != value['manifest'].get(k))
            detail += '\nBundle differences: ' + (', '.join(changed[:40]) if changed else f'none versus {other}')
        row = finding('Skills',entry['name'],detail,folder)
        retained = next((p for p,b in others if p.parent == PERSONAL and b['fingerprint'] == entry['fingerprint']), None)
        reason, meta = ownership(folder)
        if reason:
            row['detail'] += '\n' + reason
        if retained and not reason and folder.parent == project / '.agents/skills' and folder.parent != PERSONAL and entry['name'] != 'codex-detox':
            base = meta / 'codex-detox-backups' if meta else project / '.codex-detox-backups'
            action = dict(source=str(folder), backup=str(base/run/folder.name), keep=str(retained), fingerprint=entry['fingerprint'])
            key = digest(action)
            actions[key] = action
            row.update(id=key, actions=['Archive project copy','Keep'], detail=detail+f'\nRetain {retained}; preview path-dependent effects before archive.')
        rows.append(row)
    return rows, actions


def instruction_inventory(project):
    rows, rules = [], {}
    for folder in dict.fromkeys([CONFIG, *ancestry(project)]):
        for name in ['AGENTS.override.md','AGENTS.md']:
            file = folder / name
            try:
                if not guarded(file).is_file() or not file.stat().st_size:
                    continue
                text = read_bytes(file).decode('utf-8-sig')
                rows.append(finding('Memory','Instruction file','Review scope, facts, conflicts, missing rules and top-folder coverage in Codex.',file))
                for number, line in enumerate(text.splitlines(),1):
                    clean = line.strip().removeprefix('- ').strip()
                    if len(clean) >= 25 and not clean.startswith(('#','```','|')):
                        rules.setdefault(clean, []).append(f'{file}:{number}')
                    for target in re.findall(r'\]\(([^)]+)\)',line):
                        if not re.match(r'[a-zA-Z]+:|#|/',target) and not (file.parent/target.split('#')[0]).exists():
                            rows.append(finding('Memory','Missing route target',f'{file}:{number} → {target}',f'{file}:{number}'))
                break
            except (ValueError,OSError,UnicodeError) as exc:
                rows.append(finding('Memory','Manual review',str(exc),file))
                break
    for locations in rules.values():
        if len(locations) > 1:
            rows.append(finding('Memory','Repeated instruction text','\n'.join(locations)+'\nRepetition alone proves no semantic conflict.',locations[0]))
    return rows


def connector_inventory(project):
    rows = []
    paths = [CONFIG/'config.toml', *(p/'.codex/config.toml' for p in ancestry(project))]
    for file in dict.fromkeys(paths):
        try:
            if not guarded(file).is_file():
                continue
            servers = tomllib.loads(read_bytes(file).decode()).get('mcp_servers',{})
            if not isinstance(servers,dict):
                raise ValueError('Expected server table')
            for name, item in servers.items():
                state = 'Invalid server settings' if not isinstance(item,dict) else ('Disabled in configuration' if item.get('enabled') is False else 'Declared')
                rows.append(finding('Connectors',str(name),state+'; live auth/use/permissions/tools/weight unknown. Commands and credentials omitted.',file))
        except (ValueError,OSError,UnicodeError):
            rows.append(finding('Connectors','Configuration requires review','Inspect TOML/table types locally; source values omitted.',file))
    return rows


def inventory(project, run):
    rows, actions = skill_inventory(project, run)
    rows += instruction_inventory(project) + connector_inventory(project)
    for area, detail in [('Interface','Chat/sidebar/artifact/mod metadata not supplied; no idle/unused inference.'),
                         ('Skills','Standard personal/project/ancestor stores inspected; host effective/plugin/custom inventory and use remain unknown.'),
                         ('Memory','Codex must assess meaning, conflicts, stale facts and important missing folder routes.'),
                         ('Schedules','Provider task/history/model evidence not supplied; no failing/stale inference.'),
                         ('Connectors','Configuration is not a live connection; loading/use/permission evidence unavailable.')]:
        rows.append(finding(area,'Coverage',detail,project))
    return rows, actions
