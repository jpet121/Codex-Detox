"""Read-only navigation. Never produce a selection or confirmation here."""
import json
import re
from collections import Counter
from pathlib import Path

from core import digest, load, require_equal, run_path


TOTAL = re.compile(r'~([0-9]+) tokens including ancestors\.')


def route_text(row, number, seen):
    detail = row['detail']
    if row['origin'] != 'local' or row['area'] != 'Memory':
        return detail
    if row['title'] == 'Conditional reading paths':
        key = TOTAL.sub('~N tokens including ancestors.', detail)
        totals = TOTAL.findall(detail)
        if key in seen and totals:
            return f"Same paths as #{seen[key]}. Estimates in order including this base: {', '.join(totals)}."
        seen[key] = number
    if row['title'] == 'Nested instruction reading cost' or row['title'] == 'Instruction reading cost':
        lines = detail.splitlines()
        compact = []
        for i, line in enumerate(lines, 1):
            key = ('base', line)
            if key in seen:
                compact.append(f'See {seen[key]}')
            else:
                seen[key] = f'#{number} line {i}'
                compact.append(line)
        return '\n'.join(compact)
    return detail


def load_findings(folder):
    report = load(folder/'findings.json')
    require_equal(report['revision'], digest(report['items']), 'Inconsistent findings revision')
    return report


def findings(run, index=False, id=None, revision=None):
    folder = run_path(run)
    report = load_findings(folder)
    rows = report['items']
    if revision is not None:
        require_equal(revision, report['revision'], 'Stale findings revision')
    if id is not None:
        if index or not revision or len(id) < 8:
            raise ValueError('Expand with --revision and at least eight ID characters without --index')
        matches = [row for row in rows if row['id'].startswith(id)]
        require_equal(len(matches), 1, 'Unknown or ambiguous finding ID')
        print(json.dumps(matches[0], ensure_ascii=False, indent=2))
        return
    project = Path(load(folder/'run.json')['project'])
    counts = Counter(row['id'][:8] for row in rows)
    print('Read only. No approval. Expand for full provenance. Revision', report['revision'])
    seen = {}
    for number, row in enumerate(rows, 1):
        prefix = row['id'][:8]
        label = prefix if counts[prefix] == 1 else row['id']
        source = Path(row['source'])
        location = source.relative_to(project) if source.is_relative_to(project) else row['source']
        print(f"{number}. {label} {row['area']} | {row['title']} | {location}")
        if not index:
            if row['origin'] != 'local':
                print(row['origin'], row['observed_at'], row['coverage'])
            print(route_text(row, number, seen))
