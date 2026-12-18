"""Protect both coverage and the reading budget of the shipped audit workflow."""
import os
from pathlib import Path
import sys
import unittest

KIT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(KIT/'scripts'))
from inventory import finding
from routes import route_inventory

# Count each required file once. Allow a standalone copy of the inner skill.
REPO = KIT.parent if (KIT.parent/'PROVENANCE.md').is_file() else KIT
CHECKLIST = KIT/'references/analysis.md'
ENTRY = KIT/'TASKER.md'
AUDIT = [ENTRY, CHECKLIST] if REPO == KIT else [REPO/'AGENTS.md', ENTRY, CHECKLIST]
DEFERRED = [KIT/'references'/name for name in ('commands.md', 'review.md', 'support.md')]


class SelfAudit(unittest.TestCase):
    def test_shipped_audit_route(self):
        rows = route_inventory(REPO, finding)
        routes = [r for r in rows if r['title'] == 'Instruction reading cost']
        self.assertEqual(len(routes), 1)
        detail = routes[0]['detail']
        expected = sum(p.stat().st_size for p in AUDIT)
        self.assertIn(f'{len(AUDIT)} unique files, {expected} bytes,', detail)
        for path in AUDIT:
            self.assertIn(str(path.relative_to(REPO))+' — ', detail)
        for path in DEFERRED:
            self.assertNotIn(str(path.relative_to(REPO))+' — ', detail)

    def test_routine_budget(self):
        # Standard-library CI uses the scanner's character proxy. Normalize Windows checkouts.
        chars = sum(len(p.read_text(encoding='utf-8')) for p in AUDIT)
        self.assertLessEqual(chars, 9600, 'Routine audit grew. Recheck token counts and review new dependencies.')

    if os.environ.get('DETOX_CHECK_TOKENS') == '1':
        def test_offline_token_budget(self):
            # Opt in only with an installed tokenizer and preloaded vocabulary.
            from unittest.mock import patch
            import tiktoken
            with patch('tiktoken.load.read_file', side_effect=AssertionError('Preload o200k_base locally')):
                encoding = tiktoken.get_encoding('o200k_base')
            tokens = sum(len(encoding.encode_ordinary(p.read_text(encoding='utf-8'))) for p in AUDIT)
            self.assertLessEqual(tokens, 1775, 'Review the increase in the audit instruction budget.')

    def test_required_checks_and_deferred_safeguards(self):
        checklist = CHECKLIST.read_text(encoding='utf-8')
        for heading in ('Interface', 'Memory and routing', 'Skills', 'Connectors',
                        'Scheduled work', 'Usage and prospective impact', 'Measure project reading costs'):
            self.assertIn('## '+heading, checklist)
        task = ENTRY.read_text(encoding='utf-8')
        self.assertIn('separate approval', task)
        for path in DEFERRED:
            self.assertIn('('+path.relative_to(KIT).as_posix()+')', task)
            self.assertTrue(path.is_file())
        self.assertIn('## Host admission and observations', DEFERRED[0].read_text(encoding='utf-8'))
        self.assertIn('## Execute and close', DEFERRED[1].read_text(encoding='utf-8'))
        self.assertIn("exact-plan authorization", DEFERRED[1].read_text(encoding="utf-8"))
        self.assertIn('workflow.py', DEFERRED[2].read_text(encoding='utf-8'))
