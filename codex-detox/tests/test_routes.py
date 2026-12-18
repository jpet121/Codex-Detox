"""Exercise the offline instruction reader on miniature project trees."""
import sys
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / 'scripts'))
from inventory import instruction_inventory
from routes import directives


class Routes(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name).resolve()
        self.project = self.root/'project'
        self.project.mkdir()
        config = patch('inventory.CONFIG', self.root/'config')
        config.start()
        self.addCleanup(config.stop)

    def write(self, name, text):
        path = self.project/name
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_bytes(text.encode())
        return len(text.encode())

    def rows(self):
        return instruction_inventory(self.project)

    def test_hidden_engine_and_cost(self):
        size = self.write('AGENTS.md', 'Read .engine/docs/guide.md and .engine/TASKER.md before work.\nRead .engine/DECISIONS.md')
        size += self.write('.engine/TASKER.md', '1. Read DECISIONS.md and CONTEXT.md. For existing work read run.md')
        size += self.write('.engine/CONTEXT.md', 'é')
        size += self.write('.engine/DECISIONS.md', 'history'*1700)
        size += self.write('.engine/docs/guide.md', 'Read applicable DECISIONS.md')
        self.write('.engine/docs/DECISIONS.md', 'conditional')
        self.write('.engine/AGENTS.md', 'Read TASKER.md')
        self.write('.engine/.agents/skills/one/SKILL.md', 'private')
        rows = self.rows()
        detail = next(r['detail'] for r in rows if r['title']=='Instruction reading cost')
        self.assertIn(f'5 unique files, {size} bytes, {size-1} characters', detail)
        self.assertIn(f"via {Path('.engine') / 'TASKER.md'}:1", detail)
        self.assertIn('Review large required reads', detail)
        self.assertNotIn('historyhistory', detail)
        self.assertTrue({'Nested instruction reading cost','Nested skill'} <= {r['title'] for r in rows})

    def test_cycles_links_and_commands(self):
        self.write('AGENTS.md', 'Read [a](<with spaces.md#part>) and `b.md`.\nAlways run fake')
        self.write('with spaces.md','Read AGENTS.md')
        self.write('b.md','Read with%20spaces.md only for recovery')
        detail = next(r['detail'] for r in self.rows() if r['title']=='Instruction reading cost')
        self.assertIn('3 unique files', detail)
        self.assertIn('Command output excluded', detail)

    def test_conditional_and_fences(self):
        self.assertEqual(list(directives('Read A.md if blocked.\nFor setup read B.md\n~~~\nRead C.md\n~~~\nRead applicable D.md\n1. Read E.md.')),[(7,'E.md')])

    def test_maintenance_only_and_generated_output(self):
        text = ('Read [requirements](docs/requirements.md) before engineering changes.\n'
                'Read its exit code, named outcomes, and Output/Conversion Summary.md.\n'
                'Read TASKER.md before work.')
        self.assertEqual(list(directives(text)), [(3, 'TASKER.md')])

    def test_override_and_limits(self):
        self.write('AGENTS.md','Read secret.md')
        self.write('AGENTS.override.md','Read ../outside.md and huge.md')
        self.write('huge.md','a'*270000)
        self.write('.runtime/AGENTS.md','Read X.md')
        rows = self.rows()
        detail = next(r['detail'] for r in rows if r['title']=='Instruction reading cost')
        self.assertIn('1 unique files',detail)
        self.assertNotIn('secret',detail)
        self.assertTrue(any(r['title']=='Partial instruction coverage' for r in rows))
        self.assertFalse(any('Nested' in r['title'] for r in rows))

    def test_link_not_followed(self):
        self.write('AGENTS.md','Read linked.md')
        outside = self.root/'outside.md'
        outside.write_text('Read forbidden.md')
        try:
            (self.project/'linked.md').symlink_to(outside)
        except OSError:
            self.skipTest('Links unavailable')
        rows = self.rows()
        self.assertTrue(any(r['title']=='Partial instruction coverage' for r in rows))
        self.assertFalse(any('forbidden' in r['detail'] for r in rows))

    def test_original_detox_required_links(self):
        self.write('AGENTS.md', 'Read [TASKER.md](codex-detox/TASKER.md) before auditing or changing setup.')
        self.write('codex-detox/TASKER.md',
                   'Read [commands](references/commands.md); scan read-only.\n'
                   'Follow every [analysis check](references/analysis.md) and [control boundary](references/support.md).')
        for stem in ('analysis', 'commands', 'support'):
            self.write(f'codex-detox/references/{stem}.md', 'Required guidance.')
        detail = next(r['detail'] for r in self.rows() if r['title']=='Instruction reading cost')
        self.assertIn('5 unique files', detail)
        self.assertIn('analysis.md', detail)
        self.assertIn('support.md', detail)

    def test_mandatory_phrases(self):
        for prefix in ('Follow every', 'You must read', 'Required reading:', 'Always follow',
                       '2) Consult', '- Adhere to', 'You are required to review', 'Refer to'):
            with self.subTest(prefix=prefix):
                self.assertEqual(list(directives(prefix+' [policy](docs/when.md#scope).')),
                                 [(1, 'docs/when.md')])

    def test_deferred_directives_are_not_routine(self):
        for line in ('Follow instructions in plan.md if approved.', 'Follow undo.md for recovery.',
                     'Before applying, follow actions.md.', 'Consult support.md as needed.',
                     'Never follow bad.md.', 'Follow steps.md only for maintenance.',
                     'Follow [guide](https://example.org/guide.md).'):
            with self.subTest(line=line):
                self.assertEqual(list(directives(line)), [])

    def test_conditional_cost_with_shared_and_nested_guides(self):
        start = ('Read the current request. Follow process.md. Use brief.md to record decisions.\n'
                 'When building an app, read guides/app.md.\n'
                 'Consult registry.md only when selecting tools.')
        process = 'Use screen.md and baseline.md through app.md.'
        app = ('Use tools.md for stage selection. Read baseline.md.\n'
               'For screens, read screen.md. Read ../brief.md.')
        screen = 'Read baseline.md. If building an app, follow app.md.'
        docs = {'AGENTS.md': start, 'process.md': process, 'brief.md': 'brief',
                'guides/app.md': app, 'guides/tools.md': 'tools', 'guides/baseline.md': 'base',
                'guides/screen.md': screen, 'registry.md': 'optional' * 40}
        for path, text in docs.items():
            self.write(path, text)
        rows = {r['title']: r['detail'] for r in self.rows()}
        self.assertIn('3 unique files', rows['Instruction reading cost'])
        self.assertNotIn('Partial instruction coverage', rows)
        detail = rows['Conditional reading paths']
        total = sum(map(len, docs.values())) - len(docs['registry.md'])
        self.assertIn(f'~{(total+3)//4} tokens including ancestors', detail)
        self.assertIn(f"via {Path('guides/app.md')}:2", detail)
        self.assertIn('registry.md via AGENTS.md:3', detail)
        self.assertEqual(detail.count('tokens including ancestors'), 3)

    def test_branch_privacy_boundaries_and_wrapping(self):
        self.write('AGENTS.md', 'If blocked, read\n[repair](fix.md).\n'
                   'Never follow no.md. Do not read no.md.\n'
                   '~~~\nIf needed, load no.md.\n~~~\n'
                   'For release, consult ../external.md and .ssh/secret.md.')
        self.write('fix.md', 'private words. If blocked, read fix.md.')
        self.write('no.md', 'Read hidden.md.')
        self.write('.ssh/secret.md', 'Read hidden.md.')
        rows = {r['title']: r['detail'] for r in self.rows()}
        detail = rows['Conditional reading paths']
        self.assertIn('fix.md via AGENTS.md:1', detail)
        self.assertIn('excluded or external target', rows['Partial instruction coverage'])
        for value in ('private words', 'no.md', 'secret.md', 'hidden.md', 'external.md'):
            self.assertNotIn(value, detail)

    def test_conditional_limits(self):
        self.write('AGENTS.md', '\n'.join(f'If selected, read p{i}.md.' for i in range(34)))
        for i in range(34):
            self.write(f'p{i}.md', 'info')
        rows = {r['title']: r['detail'] for r in self.rows()}
        self.assertIn('conditional route limit', rows['Partial instruction coverage'])
        self.assertIn('Showing 12 largest', rows['Conditional reading paths'])
