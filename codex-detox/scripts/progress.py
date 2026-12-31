"""Compact forward and reverse workflow checkpoints. Publish the receipt last."""
import re
from core import RECORD_LIMIT, record_bytes, digest, guarded, load, save, require_equal, require_items


class Progress(dict):
    """Forward and reverse progress use separate immutable histories."""
    count = 0
    head = None
    page_size = 8
    undo_head = undo_index = None

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.prefix = {0: None}


def store_step(path, item, error):
    """A retry may reuse a published step only if its content still matches."""
    head = digest(item)
    target = guarded(path.parent / 'receipt-steps' / (head + '.json'))
    if target.exists():
        require_equal(digest(load(target)), head, error)
    else:
        save(target, item, overwrite=False)
    return head


def read_step(path, head, plan, direction):
    require_items(isinstance(head, str) and re.fullmatch('[a-f0-9]{64}', head),
                  f'Invalid {direction} step pointer')
    item = load(path.parent / 'receipt-steps' / (head + '.json'))
    require_items(isinstance(item, dict) and digest(item) == head and item.get('plan') == plan,
                  f'Invalid {direction} step')
    return item


def checkpoint(path, record):
    cursor = record['cursor']
    steps = record['steps']
    if record.get('direction') == 'undo':
        if len(steps) <= 2 or record['status'] == 'restored':
            return record
        return reverse_checkpoint(path, record)
    if (len(steps) <= 2
            or cursor == len(steps) or record['status'] in ('complete', 'restored')):
        return record
    require_equal(record['completed'], list(range(cursor)), 'Invalid workflow prefix')
    require_items(record.count <= cursor < len(steps) <= 100, 'Invalid workflow cursor')
    require_items(not any(steps[cursor+1:]), 'Unexpected future step')
    while record.count < cursor:
        index = record.count
        item = dict(plan=record['plan_hash'], index=index, previous=record.head, step=steps[index])
        # Seal a full page without modifying files reachable from a prior receipt.
        # Retain singleton links for a partial page or an oversized group.
        end = index + 1
        if record.page_size > 1 and end % record.page_size == 0:
            start = end - record.page_size
            if start in record.prefix:
                page = dict(plan=record['plan_hash'], index=start,
                            previous=record.prefix[start], steps=steps[start:end])
                if len(record_bytes(page)) <= RECORD_LIMIT:
                    item = page
        record.head = store_step(path, item, 'Workflow step changed')
        record.count += 1
        record.prefix[record.count] = record.head
    result = dict(record)
    del result['completed'], result['steps']
    result['step_checkpoint'] = dict(size=len(steps), head=record.head, active=steps[cursor])
    return result


def replay(path, value):
    record = Progress(value)
    marker = record.pop('step_checkpoint')
    require_items(isinstance(marker, dict), 'Invalid workflow checkpoint')
    if 'reverse' in marker:
        return reverse_replay(path, record, marker)
    size, cursor = marker['size'], record['cursor']
    require_items(type(size) is int and type(cursor) is int and 0 <= cursor < size <= 100,
                  'Invalid workflow checkpoint')
    steps = [{} for _ in range(size)]
    require_items(isinstance(marker.get('active'), dict), 'Invalid active workflow step')
    steps[cursor] = marker['active']
    head = record.head = marker['head']
    record.count = cursor
    end = cursor
    while end:
        record.prefix[end] = head
        item = read_step(path, head, record['plan_hash'], 'workflow')
        group = item['steps'] if 'steps' in item else [item['step']]
        require_items(isinstance(group, list) and 1 <= len(group) <= min(8, end),
                      'Invalid workflow page length')
        start = end - len(group)
        require_items(type(item['index']) is int and item['index'] == start
                      and all(isinstance(step, dict) for step in group), 'Invalid workflow step')
        steps[start:end] = group
        end = start
        head = item['previous']
    require_equal(head,None,'Invalid workflow prefix')
    record.update(completed=list(range(cursor)),steps=steps)
    return record


def reverse_checkpoint(path, record):
    """Anchor the expanded steps once per invocation, then append only the active step."""
    item = dict(plan=record['plan_hash'], previous=record.undo_head)
    if record.undo_head is None:
        item.update(steps=record['steps'],completed=record['completed'],skipped=record.get('skipped',[]))
    else:
        index = record.undo_index
        item.update(index=index, step=record['steps'][index])
    record.undo_head = store_step(path, item, 'Reverse step changed')
    result = dict(record)
    result.pop('completed')
    result.pop('skipped',None)
    result['step_checkpoint'] = dict(reverse=record.undo_head, size=len(result.pop('steps')))
    return result


def reverse_replay(path, record, marker):
    size = marker['size']
    require_items(type(size) is int and 2 < size <= 100 and record.get('direction') == 'undo',
                  'Invalid reverse checkpoint')
    head = marker['reverse']
    changes = {}
    # Multiple intent records can refer to one step. The newest version wins.
    for _ in range(4 * size + 2):
        item = read_step(path, head, record['plan_hash'], 'reverse')
        head = item['previous']
        if head is None:
            steps = item['steps']
            require_items(isinstance(steps,list) and len(steps)==size
                          and all(isinstance(step, dict) for step in steps), 'Invalid reverse base')
            for index,step in changes.items():
                steps[index] = step
            record.update(steps=steps,completed=item['completed'],skipped=item['skipped'])
            return record
        index = item['index']
        require_items(type(index) is int and 0 <= index < size,'Invalid reverse index')
        require_items(isinstance(item.get('step'), dict), 'Invalid reverse step')
        changes.setdefault(index,item['step'])
    raise ValueError('Reverse chain exceeds its bound')
