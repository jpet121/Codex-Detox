"""Path conflicts across runs sharing a Codex home."""
from pathlib import Path

from core import action_targets, guarded, load, load_receipt


def legacy_paths(owner):
    """Older pointers contain only the receipt name. Recover its local targets."""
    if owner.name != 'receipt.json':
        return ()
    plan = owner.parent/'plan.json'
    if plan.exists():
        actions = load(plan)['actions']
    else:
        actions = load_receipt(owner).get('plan', [])
    return (Path(p) for p in action_targets(actions,dependencies=True) if isinstance(p,str))


def overlapping_owners(directory, local, own, exact):
    """Inspect paths while registration is serialized. Ignore project-only gates."""
    if not local:
        return
    parents = {p for path in local for p in path.parents}
    def overlaps(path):
        return path in local or path in parents or any(p in local for p in path.parents)
    legacy = set()
    for child in guarded(directory).iterdir():
        if len(child.name) != 64 or child.name in exact:
            continue
        pointer = guarded(child/'active.json')
        if not pointer.exists():
            continue
        entry = load(pointer)
        owner = Path(entry['receipt'])
        if owner == own:
            continue
        if 'local_path' in entry:
            if entry['local_path'] and overlaps(Path(entry['local_path'])):
                yield owner, child
        elif owner not in legacy:
            legacy.add(owner)
            if any(overlaps(path) for path in legacy_paths(owner)):
                yield owner, child
