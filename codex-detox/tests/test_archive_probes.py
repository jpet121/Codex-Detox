"""Count path and ID probes across archive admission and replay."""
import contextlib
import io
import sys
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

import test_workflow as fixture

sys.path.insert(0,str(fixture.SCRIPTS))
import core
import journal


class CountedID(str):
    probes = 0

    def __hash__(self):
        CountedID.probes += 1
        return super().__hash__()

    def __eq__(self, other):
        CountedID.probes += 1
        return super().__eq__(other)


class ArchiveWork(unittest.TestCase):
    def test_overlap_order(self):
        a=dict(source='project/a',keep='keeper')
        b=dict(source='project/b',keep='keeper')
        core.reject_overlaps([a,b])
        for path in ['project/a','project/a/nested','project','keeper','keeper/child']:
            c=dict(source=path)
            for pair in ([a,c],[c,a]):
                with self.assertRaises(ValueError):
                    core.reject_overlaps(pair)

    def measure(self,root,n,half,undo):
        ids=[CountedID(f'id{i:03}') for i in range(n)]
        actions={k:dict(source=str(root/'src'/k),backup=str(root/'dst'/k),
                        keep=str(root/'shared')) for k in ids}
        record=journal.new_receipt(actions,ids,'token',None)
        start=n//2 if half else 0
        record.update(completed=ids[:] if undo else ids[:start],
                      restored=ids[::-1][:start] if undo else [])
        moved=set(record['completed'])-set(record['restored'])
        order=[]
        def observe(action,legacy):
            done=Path(action['source']).name in moved
            return dict(source='absent' if done else 'match',
                        backup='match' if done else 'absent',keep='match')
        def rename(src,dst):
            order.append(src.name)
            (moved.remove if undo else moved.add)(src.name)
        class ProbePath(type(root)):
            probes=0
            def __hash__(self):
                ProbePath.probes+=1
                return super().__hash__()
            def is_relative_to(self,*args):
                ProbePath.probes+=1
                return super().is_relative_to(*args)
        (root/'receipt.json').touch()
        CountedID.probes=0
        with (patch.object(core,'Path',ProbePath),
              patch.object(journal,'load_receipt',return_value=record),
              patch.object(journal,'mutation_scope',return_value=contextlib.nullcontext(lambda:None)),
              patch.object(journal,'fence'), patch.object(journal,'save',lambda *a:None),
              patch.object(journal,'validate_location'),patch.object(journal,'observed',observe),
              patch.object(journal,'safe_rename',rename),
              contextlib.redirect_stderr(io.StringIO()),contextlib.redirect_stdout(io.StringIO())):
            journal.archive(root,dict(project=str(root),version=3,actions=actions),ids,'token',undo)
        counts=ProbePath.probes,CountedID.probes
        self.assertEqual(order,(ids[::-1] if undo else ids)[start:])
        self.assertEqual(record['completed'],ids)
        self.assertEqual(record['restored'],ids[::-1] if undo else [])
        return counts

    def test_linear_archive_work(self):
        with tempfile.TemporaryDirectory() as tmp:
            for undo in (False,True):
                for half in (False,True):
                    samples=[self.measure(Path(tmp).resolve(),n,half,undo) for n in (20,40,80)]
                    print('Path and ID probes',undo,half,samples)
                    for column in zip(*samples):
                        self.assertGreater(column[0],0)
                        for a,b in zip(column,column[1:]):
                            self.assertLess(b,2.5*a)
