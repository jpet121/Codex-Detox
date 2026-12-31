"""Bounded source inspection only. Never import project code or invoke a hook."""
import ast
from itertools import islice
import json
import os
import stat
from core import guarded, read_bytes


def source(path, limit):
    path = guarded(path)
    if not path.is_file() or path.stat().st_nlink != 1:
        raise ValueError('Expected ordinary file')
    return read_bytes(path, limit).decode('utf-8-sig')


def read_reserved(path, expected):
    """Read only the charged bytes, even if the file grows during inspection."""
    flags = getattr(os, 'O_NONBLOCK', 0) | getattr(os, 'O_NOFOLLOW', 0)
    with open(guarded(path), 'rb', buffering=0,
              opener=lambda name, mode: os.open(name, mode | flags)) as stream:
        def check():
            info = os.fstat(stream.fileno())
            if (not stat.S_ISREG(info.st_mode) or info.st_nlink != 1 or
                    not os.path.samestat(info, expected) or info.st_size != expected.st_size):
                raise ValueError('Plugin source changed')
        check()
        raw = stream.read(expected.st_size)
        check()
        if len(raw) != expected.st_size:
            raise ValueError('Incomplete plugin source')
    return raw.decode('utf-8-sig')


def fields(node):
    if isinstance(node, ast.Dict):
        return {k.value for k in node.keys if isinstance(k, ast.Constant) and isinstance(k.value, str)}
    if isinstance(node, ast.Call) and isinstance(node.func, ast.Name) and node.func.id == 'dict':
        return {k.arg for k in node.keywords}
    return set()


def examine(tree):
    """Return structural signals and source lines, never document content."""
    hooks, encoded, handoff, pretty, sessions = [], [], [], [], []
    has_compact = paged = False
    for node in ast.walk(tree):
        keys = fields(node)
        if 'additionalContext' in keys:
            hooks.append(node.lineno)
        if 'text' in keys and 'evidence' in keys:
            handoff.append(node.lineno)
        if 'text' in keys and any('base64' in str(k).lower() for k in keys):
            encoded.append(node.lineno)
        if isinstance(node, ast.Subscript) and isinstance(node.slice, ast.Constant):
            if isinstance(node.ctx, ast.Store) and 'base64' in str(node.slice.value).lower():
                encoded.append(node.lineno)
        if isinstance(node, ast.Constant) and isinstance(node.value, str):
            value = node.value
            has_compact |= value == 'compact'
            paged |= value == 'next_offset'
            sql = ' '.join(value.lower().split())
            if sql.startswith('select ') and ' from sessions ' in sql and 'limit' not in sql and 'where' not in sql:
                sessions.append(node.lineno)
        if isinstance(node, ast.Call) and getattr(node.func, 'attr', '') == 'dumps':
            if any(k.arg == 'indent' for k in node.keywords):
                pretty.append(node.lineno)
    if hooks:
        names = {n.name for n in tree.body if isinstance(n, ast.FunctionDef) and
                 any(isinstance(x, ast.Call) and getattr(x.func,'id','') == 'context' for x in ast.walk(n))}
        yield 'Memory', 'Dynamic hook context', hooks, (
            f'Hook context builder with {len(names)} possible local callers. Check startup text and repeated arguments. '
            'Frequency and rendered length unknown.')
    if encoded or handoff:
        signals = []
        if encoded:
            signals.append('Base64 response field. Check whether text and bytes must both be sent.')
        if handoff:
            signals.append('Text and structured evidence. Check whether the narrative repeats evidence.')
        if has_compact:
            signals.append('Compact option detected. Compare both paths and retain exact recovery.')
        yield 'Connectors', 'Potential duplicate output', encoded+handoff, ' '.join(signals)
    if sessions:
        hint = 'A pagination marker exists. Confirm callers use it.' if paged else 'Check for paginated alternatives.'
        yield 'Interface', 'Session listing', sessions, 'One session query has no filter or limit. '+hint
    if pretty and any(isinstance(n, ast.Constant) and n.value == 'tools/call' for n in ast.walk(tree)):
        yield 'Connectors', 'Formatted tool response', pretty, 'Review indented JSON in tool results. Keep human exports readable.'


def plugin_findings(manifest, project, finding, problems):
    folder = manifest.parent.parent
    if not folder.is_relative_to(project):
        return
    try:
        data = json.loads(source(manifest, 65536))
        if not isinstance(data, dict):
            raise ValueError()
        declared = ', '.join(k for k in ('skills', 'hooks', 'mcpServers') if k in data)
        yield finding('Skills', 'Plugin manifest', 'Declared components: '+(declared or 'unknown')+
                      '. Installation and activation unverified.', manifest)
        if not ('hooks' in data or 'mcpServers' in data):
            return
        with os.scandir(guarded(folder)) as files:
            entries = list(islice(files, 513))
            if len(entries) > 512:
                problems.add('plugin directory limit: entries after the first 512 in filesystem order excluded; '
                             'first 32 sorted .py names sampled, then test_ names skipped')
            names = sorted(x.name for x in entries[:512] if x.name.endswith('.py'))
        if len(names) > 32:
            problems.add('plugin source file limit')
        remaining = 524288
        for name in names[:32]:
            if name.startswith('test_'):
                continue
            path = folder/name
            try:
                info = guarded(path).stat()
                if (not stat.S_ISREG(info.st_mode) or info.st_nlink != 1 or
                        info.st_size > min(remaining, 131072)):
                    raise ValueError('Unavailable or oversized plugin source')
                remaining -= info.st_size
                text = read_reserved(path, info)
                tree = ast.parse(text)
                for area, title, lines, detail in examine(tree):
                    locations = ', '.join(map(str, sorted(set(lines))[:8]))
                    yield finding(area, title, f'Lines {locations}. {detail} Static signal only.', path)
            except (OSError, ValueError, SyntaxError, RecursionError, OverflowError):
                problems.add('unavailable or unsupported plugin source')
    except (OSError, ValueError, RecursionError):
        problems.add('unavailable plugin manifest')
