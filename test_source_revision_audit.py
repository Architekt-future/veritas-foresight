import json
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest

from foresight_evidence_audit import audit


FIXTURE = Path(__file__).parent / 'experiments/evidence_group_demo.json'
REV = FIXTURE.with_name('evidence_revisions_demo.json')


class SourceRevisionAuditTests(unittest.TestCase):
    def setUp(self):
        self.rows = json.loads(FIXTURE.read_text())
        self.revisions = json.loads(REV.read_text())

    def test_revision_counterexample_and_legacy_results(self):
        original = audit(self.rows, pair_sensitivity=True, minimum_removals=True)
        raw = subprocess.check_output([sys.executable, '-B', '-m',
                                       'foresight_evidence_audit', str(FIXTURE),
                                       '--pairs', '--minimum-removals', '--revisions', str(REV)])
        current = json.loads(raw)
        cases = current.pop('source_revision_sensitivity')
        self.assertEqual(original, current)
        self.assertFalse(any(x['leader_changed'] for x in original['leave_one_source_out']))
        self.assertFalse(any(x['leader_changed'] for x in original['leave_two_sources_out']))
        self.assertEqual(original['minimum_removal_sensitivity']['minimum_removed_count'], 3)
        changed, noop, wording = cases
        self.assertEqual(changed['leaders'], ['Control-Consolidation'])
        self.assertTrue(changed['missed_by_single_removal'])
        self.assertEqual(changed['source_count'], 4)
        self.assertFalse(changed['removal_comparator']['leader_changed'])
        self.assertFalse(changed['removal_comparator']['prior_only'])
        self.assertGreater(changed['weight_redistributed_pp'], 0)
        for control in (noop, wording):
            self.assertEqual(control['weights'], original['weights']['source_only'])
            self.assertFalse(control['leader_changed'])
            self.assertEqual(control['weight_redistributed_pp'], 0)
        self.assertEqual(self.rows, json.loads(FIXTURE.read_text()))

    def test_each_revision_exactly_matches_fresh_independent_recalculation(self):
        cases = audit(self.rows, source_revisions=self.revisions)['source_revision_sensitivity']
        # Two cases target the same source; neither inherits the other's text.
        for case in cases:
            source = case['source_id']
            revised = [{**row, 'text': case['replacement_text']} if row['id'] == source else row
                       for row in self.rows]
            self.assertEqual(case['weights'], audit(revised)['weights']['source_only'])
            remaining = [row for row in self.rows if row['kind'] == 'source' and row['id'] != source]
            self.assertEqual(case['removal_comparator']['weights'],
                             audit(remaining)['weights']['source_only'])
        self.assertEqual(cases, audit(list(reversed(self.rows[:-1])),
                             source_revisions=list(reversed(self.revisions)))['source_revision_sensitivity'])

    def test_one_source_prior_only_is_not_a_missed_removal(self):
        source = self.rows[0]
        case, = audit([source], source_revisions=self.revisions[:1])['source_revision_sensitivity']
        self.assertTrue(case['leader_changed'])
        self.assertTrue(case['removal_comparator']['prior_only'])
        self.assertFalse(case['missed_by_single_removal'])
        self.assertEqual(case['removal_comparator']['leaders'], list(case['weights']))
        self.assertEqual(audit([dict(id='unknown', kind='unknown', text='Solar')],
                               source_revisions=[])['source_revision_sensitivity'], [])

    def test_reject_invalid_or_stale_revision_cases(self):
        base = self.revisions[0]
        invalid = [({}, 'must be an array'),
                   ([base] * 101, 'at most 100'),
                   ([base, {**base, 'id': ' ' + base['id']}], 'duplicate source revision'),
                   ([{**base, 'id': ' '}], 'nonblank id'),
                   ([{**base, 'source_id': 'copy'}], 'declared source'),
                   ([{**base, 'source_id': 'absent'}], 'declared source'),
                   ([{**base, 'source_id': []}], 'declared source'),
                   ([{**base, 'expected_text': base['expected_text'] + ' '}], 'does not match'),
                   ([{**base, 'replacement_text': ' '}], 'nonblank strings'),
                   ([{**base, 'expected_text': None}], 'nonblank strings')]
        for cases, message in invalid:
            with self.subTest(message=message):
                with self.assertRaisesRegex(ValueError, message):
                    audit(self.rows, source_revisions=cases)
        self.assertEqual(len(audit(self.rows, source_revisions=[{**base, 'id': str(n)}
                         for n in range(100)])['source_revision_sensitivity']), 100)

    def test_cli_rejects_null_and_stale_file(self):
        with tempfile.TemporaryDirectory() as folder:
            path = Path(folder) / 'revisions.json'
            for data, expected in [(None, 'not null'),
                                   ([{**self.revisions[0], 'expected_text': 'old'}], 'does not match')]:
                path.write_text(json.dumps(data))
                result = subprocess.run([sys.executable, '-B', '-m', 'foresight_evidence_audit',
                                         str(FIXTURE), '--revisions', str(path)],
                                        capture_output=True, text=True)
                self.assertEqual(result.returncode, 2)
                self.assertIn(expected, result.stderr)
                self.assertEqual(result.stdout, '')


if __name__ == '__main__':
    unittest.main()
