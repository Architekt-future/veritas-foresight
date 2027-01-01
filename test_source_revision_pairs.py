import json
from pathlib import Path
import subprocess
import sys
import unittest

from foresight_evidence_audit import audit

FIXTURE = Path(__file__).parent / 'experiments/evidence_group_demo.json'
REVISIONS = FIXTURE.with_name('evidence_revision_pairs_demo.json')


class SourceRevisionPairTests(unittest.TestCase):
    def setUp(self):
        self.rows = json.loads(FIXTURE.read_text())
        self.revisions = json.loads(REVISIONS.read_text())

    def test_composed_corrections_counterexample_and_controls(self):
        baseline = audit(self.rows, source_revisions=self.revisions, pair_sensitivity=True)
        report = audit(self.rows, source_revisions=self.revisions,
                       pair_sensitivity=True, revision_pair_sensitivity=True)
        pairs = report.pop('source_revision_pair_sensitivity')
        self.assertEqual(report, baseline)
        self.assertFalse(any(c['leader_changed'] for c in report['source_revision_sensitivity']))
        self.assertFalse(any(c['leader_changed'] for c in report['leave_two_sources_out']))
        self.assertEqual(len(pairs['pairs']), 5)
        self.assertEqual(pairs['incompatible_same_source'], [{
            'revision_ids': ['field-correction', 'field-wording-control'],
            'source_id': 'field'}])
        changed, = [c for c in pairs['pairs'] if c['leader_changed']]
        self.assertEqual(changed['revision_ids'], ['field-correction', 'grid-correction'])
        self.assertEqual(changed['leaders'], ['Control-Consolidation'])
        self.assertEqual(changed['source_count'], 4)
        self.assertTrue(changed['missed_by_single_revisions'])
        self.assertTrue(changed['missed_by_pair_removal'])
        self.assertAlmostEqual(changed['weight_redistributed_pp'], 21.0177, places=4)
        noop, = [c for c in pairs['pairs'] if c['revision_ids'] ==
                 ['field-wording-control', 'lab-no-op']]
        self.assertEqual(noop['weights'], report['weights']['source_only'])
        self.assertEqual(noop['weight_redistributed_pp'], 0)
        self.assertEqual(self.rows, json.loads(FIXTURE.read_text()))

    def test_exact_fresh_recalculation_and_reordering(self):
        result = audit(self.rows, source_revisions=self.revisions,
                       revision_pair_sensitivity=True)['source_revision_pair_sensitivity']
        by_id = {r['id']: r for r in self.revisions}
        for c in result['pairs']:
            replacements = {by_id[k]['source_id']: by_id[k]['replacement_text']
                            for k in c['revision_ids']}
            revised = [{**r, 'text': replacements[r['id']]} if r['id'] in replacements else r
                       for r in self.rows]
            self.assertEqual(c['weights'], audit(revised)['weights']['source_only'])
            remaining = [r for r in self.rows if r['kind'] == 'source' and r['id'] not in replacements]
            self.assertEqual(c['removal_comparator']['weights'],
                             audit(remaining)['weights']['source_only'])
        reordered = audit(list(reversed(self.rows[:-1])), source_revisions=list(reversed(self.revisions)),
                          revision_pair_sensitivity=True)['source_revision_pair_sensitivity']
        self.assertEqual(result, reordered)

    def test_prior_only_removal_and_same_source_alternatives(self):
        rows = [r for r in self.rows if r['id'] in ('field', 'grid')]
        revisions = [r for r in self.revisions if r['source_id'] in ('field', 'grid')]
        result = audit(rows, source_revisions=revisions,
                       revision_pair_sensitivity=True)['source_revision_pair_sensitivity']
        self.assertTrue(all(c['removal_comparator']['prior_only'] for c in result['pairs']))
        self.assertFalse(any(c['missed_by_pair_removal'] for c in result['pairs']))
        self.assertEqual(len(result['incompatible_same_source']), 1)
        same = [{**revisions[0], 'id': str(i)} for i in range(40)]
        result = audit(rows, source_revisions=same,
                       revision_pair_sensitivity=True)['source_revision_pair_sensitivity']
        self.assertEqual(result['pairs'], [])
        self.assertEqual(len(result['incompatible_same_source']), 780)
        empty = audit(rows, source_revisions=[],
                      revision_pair_sensitivity=True)['source_revision_pair_sensitivity']
        self.assertEqual(empty, {'pairs': [], 'incompatible_same_source': []})

    def test_pair_limits_baseline_version_and_legacy_revision_limit(self):
        with self.assertRaisesRegex(ValueError, 'requires declared'):
            audit(self.rows, revision_pair_sensitivity=True)
        cases = [{**self.revisions[0], 'id': str(i)} for i in range(41)]
        with self.assertRaisesRegex(ValueError, 'at most 40'):
            audit(self.rows, source_revisions=cases, revision_pair_sensitivity=True)
        self.assertEqual(len(audit(self.rows, source_revisions=cases)['source_revision_sensitivity']), 41)
        stale = [{**self.revisions[0], 'expected_text': 'old'}, self.revisions[1]]
        with self.assertRaisesRegex(ValueError, 'does not match'):
            audit(self.rows, source_revisions=stale, revision_pair_sensitivity=True)

    def test_cli_matches_api_and_invalid_without_revisions(self):
        cmd = [sys.executable, '-B', '-m', 'foresight_evidence_audit', str(FIXTURE)]
        output = subprocess.check_output(cmd + ['--revisions', str(REVISIONS), '--revision-pairs'])
        result = audit(self.rows, source_revisions=self.revisions, revision_pair_sensitivity=True)
        self.assertEqual(result, json.loads(output))
        self.assertEqual(output, subprocess.check_output(
            cmd + ['--revisions', str(REVISIONS), '--revision-pairs']))
        bad = subprocess.run(cmd + ['--revision-pairs'], capture_output=True, text=True)
        self.assertEqual(bad.returncode, 2)
        self.assertIn('requires declared source revisions', bad.stderr)
        self.assertEqual(bad.stdout, '')


if __name__ == '__main__':
    unittest.main()
