"""Reservation cost and malformed local configuration."""
import json
import sys
import tempfile
import unittest
from contextlib import nullcontext
from pathlib import Path
from unittest.mock import patch

import test_workflow as fixture

sys.path.insert(0,str(fixture.SCRIPTS))
import core


class Reservations(unittest.TestCase):
    def setUp(self):
        temp=tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.root=Path(temp.name).resolve()
        config=patch.object(core,'CONFIG',self.root)
        config.start()
        self.addCleanup(config.stop)

    def test_check_each_owner_once(self):
        sizes=[]
        for n in (20,40,80):
            targets=[self.root/f'{n}-{i}' for i in range(n)]
            prior=self.root/f'prior-{n}'
            core.save(prior,dict(status='restored',completed=['id'*32]*n))
            with core.mutation_scope(prior,targets) as reserve:
                reserve()
            with patch.object(core,'load_receipt',wraps=core.load_receipt) as load:
                with core.mutation_scope(self.root/'new',targets):
                    pass
                load.assert_called_once_with(prior)
                sizes.append(prior.stat().st_size)
        self.assertTrue(all(a<b<=2*a for a,b in zip(sizes,sizes[1:])))

    def test_partial_reservation_and_conflict(self):
        receipt=self.root/'own'
        core.save(receipt,dict(status='ready'))
        targets=[self.root/'one',self.root/'two']
        with core.mutation_scope(receipt,targets) as reserve:
            write=core.save
            def interrupt(path,value):
                write(path,value)
                raise OSError('interrupted')
            with patch.object(core,'save',interrupt),self.assertRaises(OSError):
                reserve()
        with core.mutation_scope(receipt,targets) as reserve:
            with patch.object(core,'save',wraps=write) as save:
                reserve()
                self.assertEqual(save.call_count,1)
        blocked=self.root/'blocked'
        core.save(blocked,dict(status='blocked'))
        core.save(next(self.root.glob('detox-locks/*/active.json')),dict(receipt=str(blocked)))
        with self.assertRaisesRegex(ValueError,'Overlapping unfinished'):
            with core.mutation_scope(receipt,targets):
                self.fail()

    def test_mixed_pointer_writes(self):
        # Simulate disk contents to isolate reservation writes from locking costs.
        for n in (10,20,40):
            actions=[dict(kind='host',provider='test',id=str(i)) for i in range(n)]
            actions+=[dict(kind='create',source=str(self.root/str(i))) for i in range(n)]
            targets=[self.root,*core.action_targets(actions,dependencies=True)]
            disk={}
            with (patch.object(core,'file_lock',lambda path:nullcontext()),
                  patch.object(Path,'exists',lambda path:path in disk),
                  patch.object(core,'load',disk.__getitem__),
                  patch.object(core,'load_receipt',return_value={'status':'ready'}),
                  patch.object(core,'save',side_effect=disk.__setitem__) as save):
                for _ in range(3*n):
                    with core.mutation_scope(self.root/'own',targets) as reserve:
                        reserve()
                self.assertEqual(save.call_count,3*n+1)


class Config(unittest.TestCase):
    setUp,cli=fixture.WorkflowTests.setUp,fixture.WorkflowTests.cli

    def test_toml_recursion_warning(self):
        file=self.project/'.codex/config.toml'
        file.parent.mkdir()
        def scan(text,**kwargs):
            file.write_text(text)
            report=Path(self.cli('detox','scan','--project',self.project,**kwargs).stdout.strip())
            self.assertTrue(report.is_file())
            self.assertNotIn('secret_value',report.read_text(encoding='utf-8'))
            return json.loads((report.parent/'findings.json').read_bytes())['items']
        rows=scan('[mcp_servers.sample]\ncommand="secret_value"')
        self.assertIn('sample',[row['title'] for row in rows])
        nested='secret_value='+'['*2000+'0'+']'*2000
        rows=scan(nested)
        # Some newer parsers can handle deeply nested arrays without recursion.
        try:
            import tomllib
            tomllib.loads(nested)
        except (RecursionError,ValueError):
            self.assertIn('Configuration requires review',[row['title'] for row in rows])
        rows=scan(nested,inject='import inventory; inventory.tomllib.loads=lambda text: (_ for _ in ()).throw(RecursionError())')
        self.assertIn('Configuration requires review',[row['title'] for row in rows])
