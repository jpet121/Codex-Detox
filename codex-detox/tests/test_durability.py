"""Exercise the file boundary with disposable inputs and injected I/O failures."""
import errno
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

import test_checkpoints as fixtures
import core
import inventory
import progress


class Durability(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name).resolve()
        self.receipt = self.root / 'receipt.json'

    def test_short_write_does_not_publish(self):
        core.save(self.receipt, {'last': 'usable'})
        original = self.receipt.read_bytes()
        def partial(path):
            stream = open(path, 'xb')
            write = stream.write
            stream.write = lambda data: write(data[:1])
            return stream
        with patch.object(core, '_private_stream', partial), self.assertRaises(OSError):
            core.save(self.receipt, {'next': 'partial'})
        self.assertEqual(self.receipt.read_bytes(), original)
        self.assertEqual(list(self.root.iterdir()), [self.receipt])

    def test_checkpoint_failures_preserve_retry(self):
        record = progress.Progress(cursor=0, steps=[{}, {}, {}], completed=[],
                                   plan_hash='fixture', status='ready')
        core.save(self.receipt, record)
        original = self.receipt.read_bytes()
        record.update(cursor=1, completed=[0], steps=[{'phase': 'done'}, {}, {}])
        for operation, error in [('fsync', OSError(errno.ENOSPC, 'disk full')),
                                 ('chmod', PermissionError(errno.EACCES, 'access denied'))]:
            with self.subTest(operation=operation), patch.object(core.os, operation, side_effect=error):
                with self.assertRaises(OSError):
                    core.save(self.receipt, record)
                self.assertEqual(self.receipt.read_bytes(), original)
                self.assertEqual(core.load_receipt(self.receipt)['cursor'], 0)
                self.assertFalse(list(self.root.rglob('.record-*')))
        core.save(self.receipt, record)
        self.assertEqual(core.load_receipt(self.receipt), record)

    def test_replaced_file_during_read(self):
        path = self.root / 'rule.md'
        path.write_bytes(b'old')
        replacement = self.root / 'replacement'
        replacement.write_bytes(b'new')
        read = core.read_bytes
        def swapped(*args):
            data = read(*args)
            replacement.replace(path)
            return data
        with patch.object(core, 'read_bytes', swapped), self.assertRaisesRegex(ValueError, 'changed'):
            core.file_identity(path)
        self.assertEqual(path.read_bytes(), b'new')

    def test_changed_skill_name_cannot_escape_protection(self):
        entry = self.root / 'SKILL.md'
        entry.write_bytes(b'---\nname: example\n---\n')
        read = inventory.read_bytes
        def changed(path):
            data = read(path)
            entry.write_bytes(b'---\nname: codex-detox\n---\n')
            return data
        with patch.object(inventory, 'read_bytes', changed), self.assertRaisesRegex(ValueError, 'changed'):
            inventory.bundle(self.root)

    def test_invalid_active_step(self):
        for bad in [None, False, [], 'done']:
            with self.subTest(bad=bad), self.assertRaisesRegex(ValueError, 'active'):
                progress.replay(self.receipt, dict(cursor=0, step_checkpoint=dict(size=3, active=bad, head=None)))


class Recovery(unittest.TestCase):
    base = fixtures.ProgressTests
    setUp, cli, edit, plan, step = base.setUp, base.cli, base.edit, base.plan, base.step

    def test_damaged_active_receipt_stops_next_and_undo(self):
        self.plan(*(self.edit(f'{n}.md') for n in range(3)))
        originals = {p: p.read_bytes() for p in self.project.glob('*.md')}
        self.step()
        path = self.folder / 'receipt.json'
        intact = path.read_bytes()
        before = {p: p.read_bytes() for p in originals}
        damaged = core.load(path)
        damaged['step_checkpoint']['active'] = []
        core.save(path, damaged)
        for command in ['next', 'undo']:
            result = self.step(command, ok=False)
            self.assertIn('Invalid active workflow step', result.stderr)
            self.assertEqual({p: p.read_bytes() for p in originals}, before)
        path.write_bytes(intact)
        self.step('undo')
        self.assertEqual({p: p.read_bytes() for p in originals}, originals)
