"""Archive checkpoint byte growth and abrupt process recovery."""
import contextlib
import io
import sys
import unittest
from unittest.mock import patch

import test_workflow as fixture

sys.path.insert(0,str(fixture.SCRIPTS))
import core
import journal


class ArchiveScaling(unittest.TestCase):
    base=fixture.WorkflowTests
    setUp, cli, pair, rescan=base.setUp, base.cli, base.pair, base.rescan

    def test_linear_receipt_bytes(self):
        def measure(n):
            ids=[f'id{i:03}' for i in range(n)]
            actions={k:dict(source=str(self.project/k),backup=str(self.root/k)) for k in ids}
            record=journal.new_receipt(actions,ids,'token',None)
            sizes=[]
            def account(path,data):
                sizes.append(len(core.record_bytes(data)))
            moved=set()
            def observe(action,legacy):
                done=action['source'] in moved
                return dict(source='absent' if done else 'match',
                            backup='match' if done else 'absent',keep='match')
            with patch.object(journal,'save',account), patch.object(journal,'validate_location'), \
                    patch.object(journal,'observed',observe), \
                    patch.object(journal,'safe_rename',lambda src,dst:moved.add(str(src))), \
                    contextlib.redirect_stderr(io.StringIO()), contextlib.redirect_stdout(io.StringIO()):
                journal.perform_archive(self.folder,dict(project=str(self.project),actions=actions),
                                        ids,record,False,False)
            self.assertEqual(record['completed'],ids)
            return sum(sizes)
        sizes=list(map(measure,[20,40,80]))
        print('Archive receipt bytes for 20/40/80 items',sizes)
        for small,large in zip(sizes,sizes[1:]):
            self.assertLess(large,2.2*small)

    def test_crash_before_and_after_second_rename(self):
        sources=[self.pair(name) for name in ['alpha','beta']]
        for timing in ['before','after']:
            self.rescan()
            selected=self.cli('detox','select','--run',self.run,'--item',1,'--item',2).stdout.strip()
            args=['--run',self.run,'--selection',selected]
            token=self.cli('detox','preview',*args).stdout.split()[-1]
            injection="journal.safe_rename=fault(journal.safe_rename, "+timing+"=\"if src.name=='beta': os._exit(75)\")"
            result=self.cli('detox','apply',*args,'--confirm',token,ok=False,inject=injection)
            self.assertEqual(result.returncode,75)
            receipt=core.load_receipt(self.folder/'receipt.json')
            self.assertEqual(receipt['completed'],receipt['ids'][:1])
            self.assertEqual(receipt['pending']['id'],receipt['ids'][1])
            self.cli('detox','undo','--run',self.run,'--confirm',token)
            for source in sources:
                self.assertEqual((source/'assets/sample.bin').read_bytes(),bytes(range(16)))
