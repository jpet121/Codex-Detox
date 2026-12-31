"""Bounded decision tracing and straight-line definition checks."""
import ast
import sys
import unittest
from pathlib import Path
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1]/'scripts'))
import output_audit as audit


class OutputTrace(unittest.TestCase):
    def test_many_writes_and_loads(self):
        for n in (250, 500, 1000):
            tree = ast.parse('d={}\nprint(json.dumps(d))\n' + 'd["root_decisions"]=1\n'*n
                             + 'print(json.dumps(d))\n'*n)
            visits = 0
            original = audit.remember_pair
            def count(hits, sink, source):
                nonlocal visits
                visits += 1
                original(hits,sink,source)
                self.assertLessEqual(len(hits),6)
            with patch.object(audit,'remember_pair',count):
                signal = audit.output_signal(tree,False)
            expected = ', '.join(f'{line} to {n+3}' for line in range(3,9))
            self.assertIn(f'lines {expected}.',signal)
            self.assertIn('dynamic decision',signal)
            self.assertLessEqual(visits,6*n)

    def test_dynamic_key_cost(self):
        for n in (250,500,1000):
            for final in ('ordinary','root_decisions'):
                tree = ast.parse('d={}\nkey="root_decisions"\n' + 'key="ordinary"\n'*(n-1)
                                 + f'key="{final}"\n' + 'd[key]=1\n'*n + 'print(json.dumps(d))')
                with patch.object(audit,'decision_literal',wraps=audit.decision_literal) as check:
                    signal = audit.output_signal(tree,False)
                self.assertLessEqual(check.call_count,3*n)
                if final=='ordinary':
                    self.assertIsNone(signal)
                else:
                    self.assertIn(f'{n+3} to {2*n+3}',signal)
                    self.assertIn('dynamic decision',signal)

    def test_unchanged_loads(self):
        for n in (100,200):
            tree = ast.parse('x={"state":1}\n'+'print(json.dumps(x))\n'*n)
            with patch.object(audit,'remember_pair',wraps=audit.remember_pair) as pairs:
                signal = audit.output_signal(tree,False)
            self.assertEqual(pairs.call_count,6)
            self.assertIn(', '.join(f'1 to {i}' for i in range(2,8)),signal)

    def test_branch_and_replacement(self):
        for source in ('x={"state":1}\nif condition: x=0\n',
                       'x=0\nif condition: x={"history":1}\n'):
            self.assertTrue(audit.output_signal(ast.parse(source+'print(json.dumps(x))'),False))
        self.assertIsNone(audit.output_signal(ast.parse(
            'd={}\nd["root_decisions"]=1\nd={}\nprint(json.dumps(d))'),False))
