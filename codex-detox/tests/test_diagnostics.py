"""Regression checks for bounded inspection and private diagnostics."""
import ast
import json
import sys
import tempfile
import unittest
from pathlib import Path
from types import SimpleNamespace
from contextlib import nullcontext
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / 'scripts'))
import inventory
import routes
import plugin_audit
from output_audit import output_signal
import test_workflow


class ScanPrivacy(unittest.TestCase):
    setUp = test_workflow.WorkflowTests.setUp
    cli = test_workflow.WorkflowTests.cli

    def test_external_target_not_probed_or_published(self):
        (self.project/'AGENTS.md').write_text('Read [guide](%2E%2E/private/runs/x/SECRET.md) [second](../HIDDEN.md) and [local](gone.md)')
        result = self.cli('detox','scan','--project',self.project,inject="""
real_stat=os.stat
def checked(path,*args,**kwargs):
    assert 'SECRET.md' not in str(path) and 'HIDDEN.md' not in str(path)
    return real_stat(path,*args,**kwargs)
os.stat=checked
""")
        folder = Path(result.stdout.strip()).parent
        for name in ('report.html','findings.json'):
            data = (folder/name).read_bytes()
            self.assertNotIn(b'SECRET.md',data)
            self.assertNotIn(b'HIDDEN.md',data)
            self.assertIn(b'gone.md',data)
        rows = json.loads((folder/'findings.json').read_bytes())['items']
        self.assertEqual(len(rows),len({row['id'] for row in rows}))
        exclusions = [row for row in rows if row['title']=='Excluded route target']
        self.assertEqual(len(exclusions),1)
        self.assertIn('2 distinct targets',exclusions[0]['detail'])




class AuditLimits(unittest.TestCase):
    def test_oversized_targets_do_not_exhaust_route_reads(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp).resolve()
            for count in (16,32,63):
                names = [f'guide{i}.md' for i in range(count)]
                for name in names:
                    (root/name).write_bytes(b'x' * (257 * 1024))
                (root/'AGENTS.md').write_text(''.join(f'Read [guide]({n})\n' for n in names))
                with patch('routes.read_bytes',wraps=routes.read_bytes) as read:
                    rows = routes.route_inventory(root,inventory.finding)
                self.assertIn('oversized document',str(rows))
                self.assertEqual([c.args[0].name for c in read.call_args_list],['AGENTS.md'])
                self.assertLessEqual(sum(c.args[1]+1 for c in read.call_args_list),4*1024*1024)

    def test_repeated_binding_expansion(self):
        class Counted(ast.Constant):
            visits = 0

            @property
            def lineno(self):
                Counted.visits += 1
                return self.line

        for count in (100,200):
            tree = ast.parse('x={"state":1}\n'+'x=2\n'*count+'print(json.dumps(x))\n'*count)
            Counted.visits = 0
            for item in tree.body[1:count+1]:
                item.value = Counted(value=2)
                item.value.line = item.lineno
            self.assertIsNone(output_signal(tree,False))
            self.assertLessEqual(Counted.visits,3*count)
        interleaved = ast.parse('x={"state":1}\nprint(json.dumps(x))\nx={"history":1}\nprint(json.dumps(x))')
        signal = output_signal(interleaved,False)
        self.assertIn('1 to 2, 3 to 4',signal)
        self.assertNotIn('1 to 4',signal)
        interleaved.body[2].value = ast.Constant(value=2)
        self.assertIn('1 to 2. Static',output_signal(interleaved,False))

    def test_plugin_sample_reports_omitted_tail(self):
        entries = [SimpleNamespace(name=n) for n in ['test_x.py','z.py']+['other']*510+['a.py']]
        root = Path('plugin')
        manifest = root/'.codex-plugin/plugin.json'
        problems = set()
        with patch('plugin_audit.source',return_value='{"hooks":{}}'), patch('plugin_audit.read_reserved',return_value='') as read, \
                patch('plugin_audit.guarded',return_value=Path(__file__)), \
                patch('plugin_audit.os.scandir',return_value=nullcontext(iter(entries))):
            list(plugin_audit.plugin_findings(manifest,root,inventory.finding,problems))
        self.assertEqual([c.args[0] for c in read.call_args_list],[root/'z.py'])
        self.assertIn('first 512 in filesystem order excluded',str(problems))
