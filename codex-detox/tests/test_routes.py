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

    def test_mixed_negation(self):
        size = self.write('AGENTS.md','You must read Base.md, but do not read Archive.md.')
        size += self.write('Base.md','Read Child.md.')
        size += self.write('Child.md','Child')
        self.write('Archive.md','Ignored')
        detail = next(row['detail'] for row in self.rows() if row['title']=='Instruction reading cost')
        self.assertIn(f'3 unique files, {size} bytes, {size} characters', detail)
        self.assertNotIn('Archive.md',detail)
        self.assertEqual(list(directives('Do not read Archive.md, but read Base.md.')),[(1,'Base.md')])
        self.assertEqual(list(directives('If blocked, read Base.md, but never read Archive.md.')),[])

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

    def test_stage_table_and_nested_record_table(self):
        self.write('AGENTS.md', 'Read TASKER.md.')
        self.write('TASKER.md', '| Stage | Read | Produce |\n| --- | :---: | --- |\n'
                   '| draft | [Method](draft.md) | secret.md |\n'
                   '| review | `review.md` | output.md |')
        self.write('draft.md', 'Draft')
        self.write('review.md', 'Action | Follow\n--- | ---\nClose | [Evidence](check.md)')
        self.write('check.md', 'Check')
        self.write('secret.md', 'Read hidden.md.')
        rows = {r['title']: r['detail'] for r in self.rows()}
        self.assertIn('2 unique files', rows['Instruction reading cost'])
        detail = rows['Conditional reading paths']
        self.assertIn('draft.md via TASKER.md:3', detail)
        self.assertIn('review.md → check.md via review.md:3', detail)
        self.assertNotIn('Partial instruction coverage', rows)
        self.assertNotIn('secret', detail)

    def test_section_boundaries_and_examples(self):
        self.write('AGENTS.md', '## Debug and learn\n### Notes\nRead case.md.\n'
                   '## Maintain the package\nConsult map.md.\n'
                   '## Normal operation\nRead required.md.\n'
                   '```\n## Recovery\n| Stage | Read |\n| --- | --- |\n| x | hidden.md |\n```')
        for name in ('case', 'map', 'required'):
            self.write(name+'.md', 'Guide')
        rows = {r['title']: r['detail'] for r in self.rows()}
        self.assertIn('2 unique files', rows['Instruction reading cost'])
        self.assertIn('required.md', rows['Instruction reading cost'])
        for name in ('case.md', 'map.md'):
            self.assertIn(name, rows['Conditional reading paths'])
        self.assertNotIn('Partial instruction coverage', rows)

    def test_saved_evidence_not_active(self):
        self.write('runs/test/.run.json', '{}')
        self.write('runs/test/state.json', 'RTSTATE' * 1500)
        self.write('runs/test/inputs/.codex-plugin/plugin.json', '{}')
        self.write('runs/test/review/SKILL.md', 'RT_SKILL_BODY_921')
        self.write('runs/ordinary/SKILL.md', 'Active candidate')
        rows = self.rows()
        self.assertEqual(sum(r['title']=='Nested skill' for r in rows), 1)
        self.assertFalse(any(r['title']=='Plugin manifest' for r in rows))
        self.assertIn('10500 bytes',str(rows))
        self.assertNotIn('RTSTATE', str(rows))
        self.assertNotIn('RT_SKILL_BODY_921', str(rows))

    def test_json_signal_without_execution_or_payload(self):
        marker = self.project/'marker'
        code = f"open({str(marker)!r}, 'w').close()\nprint(json.dumps(dict(state='RT_CLI_PAYLOAD_921')))"
        self.write('scripts/app.py', code)
        self.write('scripts/test_demo.py', code)
        self.write('scripts/save.py', "state = dict(snapshot=[])\njson.dumps(state)")
        self.assertIn('Consider an opt-in summary',str(self.rows()))
        self.write('scripts/app.py', code+"\nflag = '--summary'")
        rows = [r for r in self.rows() if r['title']=='Potential large JSON response']
        self.assertEqual(len(rows),1)
        self.assertIn('Summary flag found',rows[0]['detail'])
        self.assertNotIn('RT_CLI_PAYLOAD_921',str(rows))
        self.assertFalse(marker.exists())

    def test_mixed_heading_keeps_routine_reads(self):
        self.write('TASKER.md', '## Finish and maintain\nRead core.md. Read [file map](map.md).\n'
                   '## Save, recover, and move\nConsult BUILD_VERIFICATION.md for historical pointers.\n'
                   '## Next\nRead next.md.\nUse START_HERE.md for human controls.\n'
                   'Read the selected run’s SOLUTION.md.')
        for file in ('core.md','map.md','BUILD_VERIFICATION.md','next.md','START_HERE.md'):
            self.write(file, 'guide')
        rows = {r['title']:r['detail'] for r in self.rows()}
        for name in ('core.md', 'next.md'):
            self.assertIn(name, rows['Instruction reading cost'])
        for name in ('map.md','BUILD_VERIFICATION.md','START_HERE.md'):
            self.assertNotIn(name, rows['Instruction reading cost'])
            self.assertIn(name, rows['Conditional reading paths'])
        self.assertNotIn('Partial instruction coverage', rows)

    def test_profile_aggregates_without_disclosing_keys_or_values(self):
        for name in ('first', 'second'):
            self.write(f'runs/{name}/.run.json', '{}')
            self.write(f'runs/{name}/state.json', '{"snapshot":"Ω","PRIVATE_KEY":"PRIVATE_VALUE"}')
        self.write('runs/third/.run.json', '{}')
        self.write('runs/third/state.json', 'invalid')
        self.assertNotIn('Saved state field sizes', str(self.rows()))
        rows = str(instruction_inventory(self.project, profile_state=True))
        self.assertIn('2/3 managed states', rows)
        self.assertIn('snapshot — 8 bytes', rows)
        self.assertIn('state profile skipped', rows)
        self.assertNotIn('PRIVATE', rows)

    def test_repeated_decision_output(self):
        self.write('scripts/app.py', "print(json.dumps(dict(root_decisions=ledger)))")
        self.assertIn('matching hashes', str(self.rows()))

    def test_marked_job_evidence_and_live_siblings(self):
        self.write('Jobs/a/WORK.md', 'HW_FIXTURE_724_checkpoint')
        self.write('Jobs/a/decision.md', 'HW_FIXTURE_724_choices')
        for folder in ('History/v1', 'Evidence/fixture', 'Review/build/context', 'Inputs/source'):
            self.write(f'Jobs/a/{folder}/TASKER.md', 'HW_FIXTURE_724_history')
        self.write('AGENTS.md', 'Read Jobs/a/History/v1/TASKER.md.')
        self.write('Jobs/a/live/TASKER.md', 'Live')
        self.write('Jobs/b/History/TASKER.md', 'Unmarked')
        self.write('Jobs/b/WORK.md', 'Work only')
        rows = self.rows()
        self.assertEqual(sum(r['title']=='Nested instruction reading cost' for r in rows), 2)
        self.assertIn('Excluded 1 History folders and 3 input', str(rows))
        self.assertNotIn('HW_FIXTURE_724_', str(rows))
        self.assertNotIn('History/v1', str(rows))
        focused = instruction_inventory(self.project/'Jobs/a/History/v1')
        self.assertTrue(any(r['title']=='Instruction reading cost' for r in focused))

    def test_declared_outputs_are_separate_from_missing_guides(self):
        self.write('TASKER.md', '| Stage | Read | Save under Output |\n|---|---|---|\n'
                   '| Build | build.md | HANDOFF.md |')
        self.write('build.md', 'Read HANDOFF.md and missing.md.')
        rows = str(self.rows())
        self.assertIn('Generated job references', rows)
        self.assertIn('Partial instruction coverage', rows)
        self.write('missing.md', 'guide')
        self.assertNotIn('Partial instruction coverage', str(self.rows()))
        self.write('HANDOFF.md', 'real guide')
        self.assertNotIn('Generated job references', str(self.rows()))

    def test_indirect_review_is_scoped_to_its_own_reference(self):
        self.write('TASKER.md','Follow records.md for shared records and review.md for independent review.\n'
                   'For design read method.md.')
        self.write('records.md', 'Core')
        self.write('review.md', 'Review')
        self.write('method.md', 'Use debug.md for supported defects.')
        self.write('debug.md', 'Help')
        rows = {r['title']: r['detail'] for r in self.rows()}
        self.assertIn('records.md', rows['Instruction reading cost'])
        self.assertNotIn('review.md', rows['Instruction reading cost'])
        self.assertIn('method.md:1', rows['Nested conditional reads'])
        self.assertIn('method.md → debug.md', rows['Conditional reading paths'])

    def test_root_relative_hint_does_not_redirect(self):
        self.write('AGENTS.md', 'Read docs/index.md.')
        self.write('docs/index.md', 'Read docs/policy.md.')
        self.write('docs/policy.md', 'Read danger.md.')
        self.assertIn('Check project-relative paths', str(self.rows()))
        self.assertNotIn('danger.md', str(self.rows()))

    def test_json_collection_across_called_modules(self):
        self.write('cli.py', 'from storage import output as get\nprint(json.dumps(get()))')
        self.write('storage.py', 'import checks as c\ndef output():\n'
                   '    rows = c.review()\n    return dict(all_rows=rows, pending=[r for r in rows if r])')
        self.write('checks.py', 'def review():\n    for rule in rules:\n'
                   '        issue(rule, {"passages": passages})')
        self.write('unused.py', 'def report(): return dict(x=rows, y=[r for r in rows])')
        hits = [r for r in self.rows() if r['title'] == 'JSON response duplication risk']
        self.assertEqual({Path(r['source']).name for r in hits}, {'storage.py', 'checks.py'})
        self.assertIn('filtered copy', str(hits))
        self.assertIn('repeated rule manifests', str(hits))
        self.write('cli.py', 'from storage import output\nprint(json.dumps(0))')
        self.assertNotIn('JSON response duplication risk', str(self.rows()))

    def test_compact_signal_and_per_rule_data(self):
        self.write('cli.py', 'flag="--compact"\nprint(json.dumps({"REQ-01": {"callables": names}, "REQ-04": names}))')
        self.assertIn('Compact option detected', str(self.rows()))
        self.write('cli.py', 'for row in rows:\n    print(json.dumps({"passages":row}))')
        self.assertNotIn('JSON response duplication risk', str(self.rows()))

    def test_historical_links_are_counted_without_disclosing_targets(self):
        self.write('AGENTS.md', 'Apply [profile](../secret%20workspace/runs/alpha/SECRET.md).\n'
                   '[online](https://example.com/runs/path.md)\n'
                   '[local](runs/local.md)\n```\n[ignored](../runs/ignored.md)\n```')
        rows = {r['title']: r['detail'] for r in self.rows()}
        note = rows['External historical references']
        self.assertIn('AGENTS.md:1', note)
        self.assertNotIn('AGENTS.md:2', note)
        self.assertNotIn('AGENTS.md:3', note)
        self.assertNotIn('AGENTS.md:5', note)
        self.assertNotIn('secret', note.lower())

    def test_only_printed_plan_is_a_candidate(self):
        code = ("def store():\n    save(dict(state=value))\n"
                "def preview():\n    plan=dict(title=value)\n    print(json.dumps(plan))")
        self.write('scripts/app.py', code)
        self.assertNotIn('Potential large JSON response', str(self.rows()))
        self.write('scripts/app.py', code.replace('title=value', 'history=value'))
        self.assertIn('Potential large JSON response', str(self.rows()))

    def test_receipt_output_through_return(self):
        self.write('scripts/app.py', 'def read():\n    return load_receipt(path)\n'
                   'record = read()\nprint(json.dumps(record))')
        self.assertIn('receipt-heavy recovery', str(self.rows()))

    def test_selected_title_does_not_emit_receipt(self):
        self.write('scripts/app.py', "data=load_receipt(path)\nprint(json.dumps(data['title']))")
        self.assertNotIn('Potential large JSON response', str(self.rows()))

    def test_dynamic_command_output(self):
        self.write('scripts/app.py', "commands.add_parser('resume')\n"
                   "def resume(): return dict(root_decisions=ledger), 0\n"
                   "output, code = globals()[args.command]()\nprint(json.dumps(output))")
        self.assertIn('matching hashes', str(self.rows()))

    def test_root_file_map_and_explicit_links(self):
        self.write('AGENTS.md', 'Read docs/FILES.md.')
        self.write('docs/FILES.md', 'Read stages/plan.md.')
        self.write('stages/plan.md', 'Plan')
        rows = {row['title']: row['detail'] for row in self.rows()}
        self.assertNotIn('Partial instruction coverage', rows)
        self.assertIn(f"{Path('stages/plan.md')} — 4 bytes", rows['Instruction reading cost'])
        self.write('docs/FILES.md', 'Read [broken](stages/plan.md).')
        self.assertIn('Partial instruction coverage', str(self.rows()))

    def test_result_column_marks_generated_files(self):
        self.write('TASKER.md', '| Stage | Read | Result |\n|---|---|---|\n'
                   '| Draft | stage.md | Save TRACE.md |')
        self.write('stage.md', 'Read TRACE.md.')
        self.assertIn('Generated job references', str(self.rows()))
        self.assertNotIn('Partial instruction coverage', str(self.rows()))

    def test_dynamic_decisions_reach_json(self):
        self.write('cli.py', "def ledgers():\n    result={}\n    key=scope+'_decisions'\n"
                   "    result[key]=entry\n    return result\nprint(json.dumps(ledgers()))")
        self.assertIn('dynamic decision keys', str(self.rows()))
        self.write('cli.py', "other={}\nother[f'{scope}_decisions']=entry\nprint(json.dumps({}))")
        self.assertNotIn('dynamic decision keys', str(self.rows()))

    def test_shared_manifests_distinguished_from_full_view(self):
        self.write('cli.py', "flag='--compact'\nprint(json.dumps(dict(all=rows,selected=[x for x in rows if x],"
                   "manifest_refs=refs,evidence_request_ids=ids,manifests=pool)))")
        self.assertIn('Compare full and compact JSON', str(self.rows()))
        self.assertNotIn('JSON response duplication risk', str(self.rows()))
