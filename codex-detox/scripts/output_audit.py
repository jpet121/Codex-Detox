"""Bounded offline CLI inspection. No execution. State profiling requires explicit opt-in."""
import ast
from bisect import bisect_right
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


def decision_literal(expr):
    return any(isinstance(part, ast.Constant) and part.value in
               ('_decisions', 'root_decisions', 'run_decisions') for part in ast.walk(expr))


def remember_pair(hits, sink, source):
    pair = sink, source
    if len(hits) == 6:
        last = max(hits)
        if pair >= last or pair in hits:
            return
        hits.remove(last)
    hits.add(pair)


def output_signal(tree, compact):
    """Trace printed values through simple assignments and local returns, without execution."""
    functions = (ast.FunctionDef, ast.AsyncFunctionDef)
    definitions = {node.name: node for node in tree.body if isinstance(node, functions)}
    bindings, returns, pending = {}, {}, []
    bulky = {'state', 'snapshot', 'history', 'change_history', 'claim_evidence',
             'root_decisions', 'run_decisions', 'inventory', 'manifest', 'reviewers'}
    commands = set()
    decision_writes, decision_keys, positions = {}, {}, {}
    # A direct assignment in a scope replaces earlier definitions. Keep
    # alternatives through conditional or nested statement blocks.
    direct = set(tree.body)
    resets = {}
    scopes = [(tree, tree)]
    while scopes:
        scope, node = scopes.pop()
        if isinstance(node, functions + (ast.ClassDef, ast.Lambda)):
            scope = node
            if isinstance(node.body, list):
                direct.update(node.body)
        scopes.extend((scope, child) for child in reversed(list(ast.iter_child_nodes(node))))
        if (isinstance(node, ast.Call) and getattr(node.func, 'attr', '') == 'add_parser'
                and node.args and isinstance(node.args[0], ast.Constant) and isinstance(node.args[0].value, str)):
            commands.add(node.args[0].value)
        if isinstance(node, ast.Return) and node.value:
            returns.setdefault(scope, []).append(node.value)
        if isinstance(node, (ast.Assign, ast.AnnAssign)) and node.value:
            targets = node.targets if isinstance(node, ast.Assign) else [node.target]
            end = node.end_lineno, node.end_col_offset
            is_decision = decision_literal(node.value)
            for target in targets:
                if isinstance(target, ast.Subscript) and isinstance(target.value, ast.Name):
                    key = target.slice
                    dynamic = (decision_keys.get((scope, key.id), False)
                               if isinstance(key, ast.Name) else decision_literal(key))
                    if dynamic:
                        writes = decision_writes.setdefault((scope, target.value.id), [])
                        if not writes or writes[-1][0] != node.lineno:
                            writes.append(end)
                for name in ast.walk(target):
                    if isinstance(name, ast.Name) and isinstance(name.ctx, ast.Store):
                        binding = scope, name.id
                        replaces = node in direct and isinstance(target, ast.Name)
                        decision_keys[binding] = is_decision or (not replaces and decision_keys.get(binding, False))
                        if replaces:
                            resets.setdefault(binding, []).append(end)
                        positions.setdefault(binding, []).append(end)
                        bindings.setdefault(binding, []).append((node.value, replaces))
        if (isinstance(node, ast.Call) and getattr(node.func, 'id', '') == 'print'
                and not any(k.arg == 'file' for k in node.keywords)):
            for call in ast.walk(node):
                if isinstance(call, ast.Call) and getattr(call.func, 'attr', '') == 'dumps':
                    values = call.args[:1] or [kw.value for kw in call.keywords if kw.arg == 'obj']
                    pending.extend((scope, value, node.lineno) for value in values)

    # Earliest sinks first. Once six distinct sinks reach an expression,
    # later traversals cannot improve its display pairs or reveal new hints.
    pending.sort(key=lambda item: item[2], reverse=True)
    seen, expanded, hits, keys = {}, {}, set(), set()
    while pending:
        scope, node, sink = pending.pop()
        sinks = seen.setdefault(node, set())
        if sink in sinks or len(sinks) == 6:
            continue
        sinks.add(sink)
        found = fields(node) & bulky
        if isinstance(node, ast.Call):
            name = getattr(node.func, 'id', '')
            if name == 'load_receipt':
                found.add('receipt')
            names = {name}
            if isinstance(node.func, ast.Subscript):
                dispatch = node.func.value
                if isinstance(dispatch, ast.Call) and getattr(dispatch.func, 'id', '') == 'globals':
                    names = commands
                elif isinstance(dispatch, ast.Dict):
                    names = {v.id for v in dispatch.values if isinstance(v, ast.Name)}
            for candidate in names:
                func = definitions.get(candidate)
                pending.extend((func, value, sink) for value in returns.get(func, ()))
        # A selected field does not print the whole backing record.
        if isinstance(node, ast.Subscript) and isinstance(node.slice, ast.Constant) and isinstance(node.slice.value, str):
            if node.slice.value in bulky:
                keys.add(node.slice.value)
                remember_pair(hits, sink, node.lineno)
            continue
        if isinstance(node, ast.Name) and isinstance(node.ctx, ast.Load):
            owner = scope if (scope, node.id) in bindings else tree
            key = owner, node.id
            use = node.lineno, node.col_offset
            lines = positions.get(key, ())
            stop = len(lines) if owner != scope else bisect_right(lines, use)
            start = stop
            while start:
                start -= 1
                visits = expanded.setdefault((key, start), set())
                if sink in visits or len(visits) == 6:
                    break
                visits.add(sink)
                value, replaces = bindings[key][start]
                pending.append((owner, value, sink))
                if replaces and owner == scope:
                    break
            writes = decision_writes.get(key, ())
            boundaries = resets.get(key, ())
            before = bisect_right(boundaries, use) if owner == scope else 0
            first = bisect_right(writes, boundaries[before-1]) if before else 0
            for position in writes[first:first+6]:
                if position > use:
                    break
                remember_pair(hits, sink, position[0])
                keys.add('dynamic_decisions')
        if found:
            keys.update(found)
            remember_pair(hits, sink, node.lineno)
        pending.extend((scope, child, sink) for child in ast.iter_child_nodes(node))
    if hits:
        lines = ', '.join(f'{source} to {sink}' for sink, source in sorted(hits)[:6])
        hint = 'Summary flag found. Compare it with full output.' if compact else 'Consider an opt-in summary.'
        if 'dynamic_decisions' in keys:
            hint += ' Check dynamic decision keys and verified index fallback.'
        if keys & {'root_decisions', 'run_decisions', 'dynamic_decisions'}:
            hint += ' Check repeated decision text. Reuse prior reads only on matching hashes, otherwise return full text.'
        if 'receipt' in keys:
            hint += ' Measure receipt-heavy recovery separately from fresh status. Preserve complete history.'
        return (f'Possible JSON stdout inputs at lines {lines}. Static candidates only. '
                f'Confirm data flow and benchmark actual output. {hint} Nothing executed.')


def local_calls(tree, path):
    """Resolve simple sibling imports and calls, without following arbitrary module paths."""
    aliases = {}
    for node in tree.body:
        if isinstance(node, ast.ImportFrom) and node.level <= 1 and node.module and node.module.isidentifier():
            for name in node.names:
                aliases[name.asname or name.name] = (node.module, name.name)
        if isinstance(node, ast.Import):
            for name in node.names:
                if name.name.isidentifier():
                    aliases[name.asname or name.name] = (name.name, None)
    for node in ast.walk(tree):
        if not isinstance(node, ast.Call):
            continue
        func = node.func
        base = func.value if isinstance(func, ast.Attribute) else func
        module, symbol = aliases.get(getattr(base, 'id', None), (None, None))
        if module and (symbol or isinstance(func, ast.Attribute)):
            yield path.with_name(module + '.py'), symbol or func.attr


def duplicate_collection(node):
    """Check for a full collection beside a second filtered copy of its elements."""
    if isinstance(node, ast.Dict):
        values = node.values
    elif isinstance(node, ast.Call) and getattr(node.func, 'id', '') == 'dict':
        values = [k.value for k in node.keywords]
    else:
        return False
    names = {v.id for v in values if isinstance(v, ast.Name)}
    for value in values:
        if isinstance(value, ast.ListComp) and len(value.generators) == 1:
            gen = value.generators[0]
            if (isinstance(gen.iter, ast.Name) and gen.iter.id in names
                    and isinstance(gen.target, ast.Name) and isinstance(value.elt, ast.Name)
                    and gen.target.id == value.elt.id):
                return True
    return False


def manifest_lines(tree):
    """Flag shared rule inputs and per-rule loops attaching a complete manifest."""
    for node in ast.walk(tree):
        if isinstance(node, ast.Dict) and sum(name.startswith('REQ-') for name in fields(node)) > 1:
            direct = {v.id for v in node.values if isinstance(v, ast.Name)}
            seen = Counter(value.id for value in ast.walk(node)
                           if isinstance(value, ast.Name) and isinstance(value.ctx, ast.Load))
            if any(seen[name] > 1 for name in direct):
                yield node.lineno
        if isinstance(node, ast.For):
            assigned = {v.id for v in ast.walk(node) if isinstance(v, ast.Name) and isinstance(v.ctx, ast.Store)}
            for child in ast.walk(node):
                if not isinstance(child, ast.Dict):
                    continue
                for key, value in zip(child.keys, child.values):
                    if (isinstance(key, ast.Constant) and key.value in ('passages', 'callables', 'manifest', 'assertions')
                            and isinstance(value, ast.Name) and value.id not in assigned):
                        yield child.lineno


def response_paths(modules, finding):
    """Join structural signals only within the bounded, locally called module graph."""
    for source_path, (sinks, compact, _, _, _, _) in modules.items():
        if not sinks:
            continue
        seen, pending = set(), [source_path]
        while pending:
            path = pending.pop()
            if path in seen:
                continue
            seen.add(path)
            _, _, calls, _, duplicates, manifests = modules[path]
            pending.extend(dest for dest, symbol in calls if dest in modules and symbol in modules[dest][3])
            if not duplicates and not manifests:
                continue
            message = [f'JSON stdout in {source_path.name} line {min(sinks)}.',
                       'Static call candidates only. Verify actual response data before estimating savings.']
            if compact == 'shared':
                message.append('Shared manifests and request IDs detected. Check full output separately. '
                               'Measure remaining statistics and selected records in compact views.')
                if duplicates:
                    message.append(f'Full collection candidates at lines {duplicates[:6]}.')
                if manifests:
                    message.append(f'Rule manifest candidates at lines {manifests[:6]}.')
                yield finding('Memory', 'Compare full and compact JSON', ' '.join(message), path)
                continue
            if duplicates:
                message.append(f'Collection and filtered copy at lines {duplicates[:6]}. Check whether IDs can replace repeated content.')
            if manifests:
                message.append(f'Possible repeated rule manifests at lines {manifests[:6]}. '
                               'Share identical details while retaining every rule, source, locator and status.')
            message.append('Compact option detected. Compare views.' if compact else 'Consider an opt-in compact view.')
            yield finding('Memory', 'JSON response duplication risk', ' '.join(message), path)


def cli_findings(paths, finding, problems):
    modules = {}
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
            tree = ast.parse(text)
            nodes = list(ast.walk(tree))
            sinks = [n.lineno for n in nodes if isinstance(n, ast.Call)
                     and getattr(n.func, 'id', '') == 'print' and not any(k.arg == 'file' for k in n.keywords)
                     and any(isinstance(c, ast.Call) and getattr(c.func, 'attr', '') == 'dumps'
                             for c in ast.walk(n))]
            compact = any(isinstance(n, ast.Constant) and n.value in ('--summary', '--compact', '--brief')
                          for n in nodes)
            labels = {n.value for n in nodes if isinstance(n, ast.Constant) and isinstance(n.value, str)}
            labels.update(n.arg for n in nodes if isinstance(n, ast.keyword))
            if compact and {'manifest_refs', 'evidence_request_ids', 'manifests'} <= labels:
                compact = 'shared'
            defined = {n.name for n in tree.body if isinstance(n, (ast.FunctionDef, ast.AsyncFunctionDef))}
            modules[path] = (sinks, compact, set(local_calls(tree, path)), defined,
                             sorted(n.lineno for n in nodes if duplicate_collection(n)),
                             sorted(set(manifest_lines(tree))))
            signal = output_signal(tree, compact) if sinks else None
            if signal:
                yield finding('Memory', 'Potential large JSON response', signal, path)
        except (OSError, ValueError, SyntaxError, RecursionError, OverflowError):
            problems.add('unavailable or unsupported CLI source')
    yield from response_paths(modules, finding)
