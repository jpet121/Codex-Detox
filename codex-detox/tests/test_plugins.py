"""Plugin discovery uses data only, including when sample code has side effects."""
import json
from pathlib import Path
import sys
import tempfile
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parents[1]/'scripts'))
from benchmark import measure
from inventory import finding
from routes import route_inventory


class Plugins(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name).resolve()
        self.plugin = self.root/'plugins/example'
        manifest = self.plugin/'.codex-plugin/plugin.json'
        manifest.parent.mkdir(parents=True)
        manifest.write_text(json.dumps(dict(hooks='./hooks/hooks.json', skills='./skills/', mcpServers='./.mcp.json')))

    def rows(self):
        return route_inventory(self.root, finding)

    def test_skill_layouts_and_static_signals(self):
        for p in (self.plugin/'skills/SKILL.md', self.root/'easy-start/skill/SKILL.md'):
            p.parent.mkdir(parents=True)
            p.write_text('secret text')
        marker = self.root/'marker'
        (self.plugin/'example.py').write_text(f"""
open({str(marker)!r},'w').close()
def context(text):
    return {{"additionalContext": text}}
def reply():
    return dict(text='secret text', exact_bytes_base64='hidden')
""")
        rows = self.rows()
        self.assertFalse(marker.exists())
        self.assertNotIn('secret text', str(rows))
        names = [r['title'] for r in rows]
        self.assertEqual(names.count('Nested skill'), 2)
        self.assertTrue({'Plugin manifest','Dynamic hook context','Potential duplicate output'} <= set(names))
        self.assertTrue(all(r['actions']==['Keep','Manual review'] for r in rows))

    def test_legacy_and_compact_paths(self):
        p = self.plugin/'server.py'
        p.write_text("""method = 'tools/call'
query = 'SELECT * FROM sessions ORDER BY seen DESC'
text = json.dumps(result, indent=2)
if args.get('compact'):
    return_value = dict(text=text, evidence=evidence)
""")
        rows = {r['title']:r['detail'] for r in self.rows()}
        self.assertIn('Compact option', rows['Potential duplicate output'])
        self.assertIn('Session listing', rows)
        self.assertIn('Formatted tool response', rows)
        p.write_text("method = 'tools/call'\ntext = json.dumps(result)")
        self.assertEqual([r['title'] for r in self.rows()], ['Plugin manifest'])

    def test_linked_and_invalid_source(self):
        (self.plugin/'invalid.py').write_text('def (')
        self.assertIn('Partial instruction coverage', [r['title'] for r in self.rows()])
        outside = self.root/'outside.py'
        outside.write_text("result = dict(text=t, evidence=data)")
        try:
            (self.plugin/'linked.py').symlink_to(outside)
        except OSError:
            return
        self.assertNotIn('Potential duplicate output', [r['title'] for r in self.rows()])

    def test_benchmark(self):
        a,b = self.root/'a', self.root/'b'
        a.write_text('a'*40)
        b.write_text('b'*8)
        self.assertEqual(measure(a,b)['reduction_percent'],80)
        self.assertEqual(measure(b,a)['reduction_percent'],-400)
        a.write_text('')
        self.assertIsNone(measure(a,b)['reduction_percent'])
