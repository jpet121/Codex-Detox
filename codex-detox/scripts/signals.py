"""Static hints only. Never import a scanned module."""

import ast
import re

from core import raw


def _plugin(p, text, emit):
    if "additionalContext" in text:
        emit("Dynamic hook context", "Measure generated context separately.", p)
    if re.search(r"\btext\b", text) and re.search(r"\b(evidence|exact_bytes_base64)\b", text):
        emit(
            "Potential duplicate output",
            "Compact option available" if "compact" in text else "Compare text and evidence.",
            p,
        )
    if re.search(r"from\s+sessions\b", text, re.I):
        emit("Session listing", "Review pagination.", p)
    if "tools/call" in text and "indent=" in text:
        emit("Formatted tool response", "Compare compact encoding.", p)


def _symbols(p, tree):
    imports = {}
    values = {}
    functions = {}
    for node in ast.walk(tree):
        if isinstance(node, (ast.Import, ast.ImportFrom)):
            for x in node.names:
                imports[x.asname or x.name] = p.with_name(
                    (getattr(node, "module", None) or x.name).split(".")[0] + ".py"
                )
        if isinstance(node, ast.FunctionDef):
            functions[node.name] = node
        if isinstance(node, ast.Assign):
            for name in ast.walk(node.targets[0]):
                if isinstance(name, ast.Name):
                    values[name.id] = node.value
    return imports, values, functions


def _signals(p, s, text, compact, report):
    if re.search(r"\b(history|state|snapshot|load_receipt|receipt|root_decisions)\b", s):
        note = "Summary flag found" if "--summary" in text else "Consider an opt-in summary"
        if "receipt" in s:
            note += " for receipt-heavy recovery"
        if "_decisions" in s:
            note += " with matching hashes"
        report(p, "Potential large JSON response", note)
    if "_decisions" in s and "root_decisions" not in s:
        report(p, "Decision output", "Inspect dynamic decision keys")
    if "manifest_refs" in s and "evidence_request_ids" in s:
        report(p, "Shared manifests", "Compare full and compact JSON")
    elif (
        re.search(r"\[.*? for .*? in ", s)
        or ("for rule in" in s and "passages" in s)
        or len(set(re.findall(r"REQ-\d+", s))) >= 2
    ):
        report(
            p,
            "JSON response duplication risk",
            ("Compact option detected. " if compact else "")
            + (
                "Check repeated rule manifests"
                if "passages" in s
                else "Compare a filtered copy with the full collection"
            ),
        )


def _modules(paths, plugins, emit, partial):
    modules = {}
    size = 0
    for p in paths[:300]:
        try:
            data = raw(p, 262144)
            size += len(data)
            if size > 4194304:
                partial("Python size limit")
                break
            text = data.decode("utf-8-sig")
            tree = ast.parse(text)
        except (SyntaxError, ValueError, OSError, RecursionError):
            partial("Python source unavailable")
            continue
        modules[p] = tree, text
        if any(p.is_relative_to(folder) for folder in plugins):
            _plugin(p, text, emit)
    if len(paths) > 300:
        partial("Python file limit")
    return modules


def _printed_json(tree):
    for node in ast.walk(tree):
        if not isinstance(node, ast.Call) or getattr(node.func, "id", "") != "print":
            continue
        for arg in node.args:
            if isinstance(arg, ast.Call) and getattr(arg.func, "attr", "") == "dumps" and arg.args:
                yield arg.args[0]


def _trace(p, expr, seen, compact, modules, report):
    if p not in modules or p in seen:
        return
    tree, text = modules[p]
    seen.add(p)
    imports, values, functions = _symbols(p, tree)
    todo = [expr]
    visited = set()
    parts = []
    while todo and len(visited) < 100:
        x = todo.pop()
        if x in visited:
            continue
        visited.add(x)
        parts.append(ast.unparse(x))
        if isinstance(x, ast.Subscript):
            continue
        for y in ast.walk(x):
            if not isinstance(y, ast.Name):
                continue
            if y.id in values:
                todo.append(values[y.id])
            if y.id in functions:
                todo.append(functions[y.id])
            q = imports.get(y.id)
            if q in modules:
                _trace(q, modules[q][0], seen, compact, modules, report)
    s = "\n".join(parts)
    if "globals()" in s:
        s += "\n" + text
    _signals(p, s, text, compact, report)


def analyze(paths, plugins, emit, partial):
    modules = _modules(paths, plugins, emit, partial)
    flagged = set()

    def report(p, title, note):
        if (p, title) not in flagged:
            emit(title, note, p)
            flagged.add((p, title))

    for p, (tree, text) in modules.items():
        for expr in _printed_json(tree):
            _trace(p, expr, set(), "--compact" in text, modules, report)
