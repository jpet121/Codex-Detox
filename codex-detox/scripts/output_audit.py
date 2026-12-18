"""Bounded offline CLI inspection. Never execute code or read saved run contents."""
import ast

from core import guarded
from plugin_audit import fields, source


def ordinary(path):
    return guarded(path).is_file() and path.stat().st_nlink == 1


def saved_run(folder, project):
    """A directory name alone cannot turn a live project into historical evidence."""
    return (folder != project and folder.parent.name == 'runs'
            and ordinary(folder / '.run.json') and ordinary(folder / 'state.json'))


def run_finding(project, sizes, finding):
    large = sum(size >= 8192 for size in sizes)
    return finding('Memory', 'Stored run evidence',
                   f'Skipped {len(sizes)} managed run folders during discovery. '
                   f'{large} state files at least 8 KiB. Largest {max(sizes)} bytes. '
                   'Embedded skills and plugins are evidence here. Inspect active installations separately. '
                   'File sizes do not establish CLI output or token use.', project)


def output_signal(tree):
    """Require a JSON stdout path plus a candidate bulky structure in the same module."""
    sinks, payloads, compact = [], [], False
    for node in ast.walk(tree):
        if isinstance(node, ast.Constant) and node.value in ('--summary', '--compact', '--brief'):
            compact = True
        if isinstance(node, ast.Call) and getattr(node.func, 'id', '') == 'print':
            if any(k.arg == 'file' for k in node.keywords):
                continue
            for call in ast.walk(node):
                if isinstance(call, ast.Call) and getattr(call.func, 'attr', '') == 'dumps':
                    sinks.append(node.lineno)
                    break
        if fields(node) & {'state', 'snapshot', 'history', 'change_history', 'claim_evidence',
                           'root_decisions', 'run_decisions', 'inventory', 'manifest', 'reviewers'}:
            payloads.append(node.lineno)
    if sinks and payloads:
        lines = ', '.join(str(n) for n in sorted(set(payloads))[:6])
        hint = 'Summary flag found. Compare it with full output.' if compact else 'Consider an opt-in summary.'
        return (f'JSON print at line {min(sinks)}. State, history or evidence fields at lines {lines}. '
                'Same-file signal only. Confirm data flow and benchmark representative outputs. '
                f'{hint} Preserve full evidence, changes and current checks. Nothing executed.')


def cli_findings(paths, finding, problems):
    remaining = 524288
    for path in paths:
        try:
            if not ordinary(path):
                raise ValueError()
            size = path.stat().st_size
            if size > min(131072, remaining):
                problems.add('CLI source budget')
                continue
            remaining -= size
            text = source(path, size)
            if 'print' not in text or 'dumps' not in text:
                continue
            signal = output_signal(ast.parse(text))
            if signal:
                yield finding('Memory', 'Potential large JSON response', signal, path)
        except (OSError, ValueError, SyntaxError, RecursionError, OverflowError):
            problems.add('unavailable or unsupported CLI source')
