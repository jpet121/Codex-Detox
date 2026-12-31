"""Legacy snapshot failures must preserve both the old receipt and foreign files."""
import json
import sys
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

sys.path.insert(0,str(Path(__file__).resolve().parents[1]/'scripts'))
import core
from observations import migrate_observations


class MigrationCleanup(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        root = Path(temp.name).resolve()
        self.history = root/'receipt-observations'
        self.path = root/'receipt.json'
        self.raw = b'{ "observations": [], "status": "ready" }\r\n' + b' ' * core.RECORD_LIMIT
        self.path.write_bytes(self.raw)

    def migrate(self):
        record = json.loads(self.raw)
        migrate_observations(record,self.path)
        self.assertEqual(Path(record['legacy_receipt_archive']).read_bytes(),self.raw)

    def test_retry_after_failure(self):
        for owner, name in ((core,'_write_synced'),(core.os,'fsync'),(core.os,'chmod'),(core,'exclusive_move')):
            with self.subTest(stage=name), patch.object(owner,name,side_effect=OSError('injected')):
                for _ in range(2):
                    with self.assertRaisesRegex(OSError,'injected'):
                        self.migrate()
                    self.assertEqual(self.path.read_bytes(),self.raw)
                    self.assertEqual(list(self.history.iterdir()),[])
        self.migrate()

    def test_substituted_temporary(self):
        def substitute(temp,target):
            temp.rename(self.history/'preserved')
            temp.write_bytes(b'foreign')
            raise OSError('interrupted')
        with patch.object(core,'exclusive_move',substitute), self.assertRaisesRegex(OSError,r'could not clean .*\.legacy-'):
            self.migrate()
        self.assertEqual(self.path.read_bytes(),self.raw)
        foreign = next(self.history.glob('.legacy-*'))
        self.migrate()
        self.assertEqual(foreign.read_bytes(),b'foreign')

    def test_competing_destination(self):
        move = core.exclusive_move
        def occupy(temp,target):
            target.write_bytes(b'foreign')
            move(temp,target)
        with patch.object(core,'exclusive_move',occupy), self.assertRaises(OSError):
            self.migrate()
        self.assertEqual(self.path.read_bytes(),self.raw)
        self.assertEqual(list(self.history.glob('.legacy-*')),[])
        self.assertEqual(next(self.history.glob('legacy-*')).read_bytes(),b'foreign')
