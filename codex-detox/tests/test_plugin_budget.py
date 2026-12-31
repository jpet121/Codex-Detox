"""Count Python payload bytes independently of the plugin manifest."""
import codecs
import sys
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

sys.path.insert(0,str(Path(__file__).resolve().parents[1]/'scripts'))
import plugin_audit as audit


class PluginBudget(unittest.TestCase):
    def test_raw_budget(self):
        size = 131072
        signal = b'dict(additionalContext=1)\n#'
        valid = signal.ljust(size)
        bom = (codecs.BOM_UTF8+signal).ljust(size)
        invalid = valid[:-1]+bytes([255])
        for files,expected,warning in [
                ([valid]*4,4,False),([invalid]*32,0,True),
                ([bom]*4+[b'x'],4,True),([valid+b'x']+[valid]*4,4,True),
                ([invalid,bom,valid,valid,valid],3,True)]:
            with self.subTest(expected=expected, count=len(files)), tempfile.TemporaryDirectory() as tmp:
                root = Path(tmp).resolve()
                manifest = root/'.codex-plugin/plugin.json'
                manifest.parent.mkdir()
                manifest.write_text('{"hooks":{}}')
                for i,data in enumerate(files):
                    (root/f'{i:02}.py').write_bytes(data)
                counts = []
                def counted(path,*args,**kwargs):
                    self.assertEqual(path.suffix,'.py')
                    stream = open(path,*args,**kwargs)
                    read = stream.read
                    def observe(n):
                        raw = read(n)
                        counts.append(len(raw))
                        return raw
                    stream.read = observe
                    return stream
                problems = set()
                with patch.object(audit,'open',counted,create=True):
                    rows = list(audit.plugin_findings(manifest,root,lambda *a:a,problems))
                self.assertEqual(counts,[size]*4)
                self.assertEqual([row[1] for row in rows[1:]],['Dynamic hook context']*expected)
                self.assertEqual(bool(problems),warning)

    def test_growth_refused(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp).resolve()/'module.py'
            path.write_bytes(b'x'*131072)
            expected = path.stat()
            with path.open('ab') as stream:
                stream.write(b' ')
            with self.assertRaisesRegex(ValueError,'changed'):
                audit.read_reserved(path,expected)
