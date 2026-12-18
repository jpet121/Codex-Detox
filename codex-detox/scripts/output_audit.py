"""Bounded offline CLI inspection. No execution. State profiling requires explicit opt-in."""
import ast
from collections import Counter
import json

from core import guarded, read_bytes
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
                   'File sizes do not establish CLI output or token use. Use --profile-state for field sizes.', project)


# Only these labels may appear in the report. Project-defined keys can contain secrets.
PROFILE_FIELDS = frozenset({
    'snapshot', 'change_history', 'history', 'claim_evidence', 'inventory', 'manifest',
    'reviewers', 'root_decisions', 'run_decisions', 'unexplained_changes', 'evidence',
    'completed_work', 'pending_issues', 'sources', 'artifacts', 'messages', 'logs',
})


def state_profile(project, states, finding, problems):
    """Aggregate compact JSON value sizes. Bound inputs and never echo payloads."""
    totals = Counter()
    remaining = 4 * 1024 * 1024
    measured = 0
    for index, (path, size) in enumerate(sorted(states.items(), key=lambda pair: -pair[1])):
        if index >= 32:
            break
        if size > min(1048576, remaining):
            continue
        remaining -= size
        try:
            if not ordinary(path):
                continue
            state = json.loads(read_bytes(path, size).decode('utf-8-sig'))
            if not isinstance(state, dict):
                continue
            sizes = Counter()
            for name, value in state.items():
                encoded = json.dumps(value, ensure_ascii=False, separators=(',', ':'), allow_nan=False)
                sizes[name if name in PROFILE_FIELDS else 'other fields'] += len(encoded.encode('utf-8'))
            totals.update(sizes)
            measured += 1
        except (OSError, ValueError, TypeError, RecursionError, OverflowError):
            continue
    if measured != len(states):
        problems.add('state profile skipped invalid, unsafe or over-budget data')
    detail = [f'{measured}/{len(states)} managed states profiled. Compact UTF-8 JSON value bytes, aggregated.',
              'Excludes field names and outer formatting. Compare actual full and summary responses separately.',
              'Keep evidence on disk. Return counts and pointers for large history fields. Preserve live checks.']
    detail.extend(f'{key} — {size} bytes' for key, size in totals.most_common())
    return finding('Memory', 'Saved state field sizes', '\n'.join(detail), project)


def output_signal(tree):
    """Require a JSON stdout path plus a candidate bulky structure in the same module."""
    sinks, payloads, compact, ledgers = [], [], False, set()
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
        ledgers.update(fields(node) & {'root_decisions', 'run_decisions'})
        if fields(node) & {'state', 'snapshot', 'history', 'change_history', 'claim_evidence',
                           'root_decisions', 'run_decisions', 'inventory', 'manifest', 'reviewers'}:
            payloads.append(node.lineno)
    if sinks and payloads:
        lines = ', '.join(str(n) for n in sorted(set(payloads))[:6])
        hint = 'Summary flag found. Compare it with full output.' if compact else 'Consider an opt-in summary.'
        if ledgers:
            hint += ' Check repeated decision text. Reuse prior reads only on matching hashes, otherwise return full text.'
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
