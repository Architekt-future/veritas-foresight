import json
from pathlib import Path
import subprocess
import sys
import unittest

from foresight_evidence_audit import audit


DEMO = Path(__file__).parent / 'experiments/evidence_demo.json'


class EvidenceAuditTests(unittest.TestCase):
    def setUp(self):
        self.rows = json.loads(DEMO.read_text())

    def test_ten_reprints_cannot_move_source_only_weights(self):
        with_echo = audit(self.rows)
        original = audit(self.rows[:4])
        self.assertEqual(with_echo['eligible_sources'], 4)
        self.assertEqual(with_echo['weights']['source_only'], original['weights']['source_only'])
        self.assertEqual(with_echo['leaders']['source_only'], ['Green-Symbiosis'])
        self.assertEqual(with_echo['leaders']['each_record_naive'], ['Tech-Acceleration'])
        last = with_echo['records'][-1]
        self.assertEqual(last['source_ancestors'], ['tech-origin'])
        self.assertFalse(last['counted'])

    def test_leave_out_recomputes_weights(self):
        r = audit(self.rows)
        x = next(a for a in r['leave_one_source_out'] if a['removed_source'] == 'climate-survey')
        alternate_source_rows = [v for v in self.rows[:4] if v['id'] != 'climate-survey']
        compare = audit(alternate_source_rows)['weights']['source_only']
        for k, v in compare.items():
            self.assertAlmostEqual(v, x['weights'][k])
        self.assertTrue(x['leader_changed'])
        self.assertEqual(x['leaders'], ['Control-Consolidation'])

    def test_generated_and_unknown_do_not_become_independent(self):
        extra = [
            dict(id='u', kind='unknown', text='AI and data.'),
            dict(id='i', kind='interpretation', text='Solar.', parents=['u', 'tech-origin']),
            dict(id='g', kind='generated', text='AI tech.', parents=['i']),
        ]
        x = audit(extra + self.rows)
        self.assertEqual(x['weights']['source_only'], audit(self.rows)['weights']['source_only'])
        self.assertEqual(x['records'][2]['source_ancestors'], ['tech-origin'])
        self.assertTrue(x['records'][2]['has_unresolved_ancestry'])
        self.assertFalse(x['records'][2]['counted'])

    def test_rejects_duplicate_origin_dangling_parent_and_cycle(self):
        duplicate = {**self.rows[0], 'id': 'copy'}
        with self.assertRaisesRegex(ValueError, 'duplicate source origin'):
            audit([duplicate] + self.rows)
        with self.assertRaisesRegex(ValueError, 'unknown parent'):
            audit([dict(id='x', kind='reprint', text='AI', parents=['missing'])])
        with self.assertRaisesRegex(ValueError, 'cycle'):
            audit([dict(id='x', kind='reprint', text='AI', parents=['x'])])

    def test_pair_audit_detects_flip_missed_by_every_single_removal(self):
        fixture = DEMO.with_name('evidence_pair_demo.json')
        rows = json.loads(fixture.read_text())
        data = subprocess.check_output([sys.executable, '-B', '-m',
                                        'foresight_evidence_audit', str(fixture), '--pairs'])
        result = json.loads(data)
        self.assertNotIn('leave_two_sources_out', audit(rows))
        self.assertFalse(any(row['leader_changed'] for row in result['leave_one_source_out']))
        pairs = result['leave_two_sources_out']
        self.assertEqual(pairs, audit(list(reversed(rows)), pair_sensitivity=True)['leave_two_sources_out'])
        self.assertEqual(pairs, audit(rows[:-1], pair_sensitivity=True)['leave_two_sources_out'])
        self.assertEqual(len(pairs), 3)
        flagged = [row for row in pairs if row['missed_by_single_removals']]
        self.assertEqual(len(flagged), 1)
        self.assertEqual(flagged[0]['removed_sources'], ['field', 'grid'])
        self.assertEqual(flagged[0]['leaders'], ['Control-Consolidation'])
        for pair in pairs:
            remaining = [row for row in rows[:-1] if row['id'] not in pair['removed_sources']]
            fresh = audit(remaining)['weights']['source_only']
            for name in fresh:
                self.assertAlmostEqual(pair['weights'][name], fresh[name])

    def test_pair_audit_bounds_work_and_handles_fewer_than_two_sources(self):
        self.assertEqual(audit(self.rows[:1], pair_sensitivity=True)['leave_two_sources_out'], [])
        rows = [dict(id=str(n), kind='source', origin=f'synthetic-{n}', text='solar')
                for n in range(41)]
        with self.assertRaisesRegex(ValueError, 'at most 40'):
            audit(rows, pair_sensitivity=True)

    def test_long_chain_and_cli(self):
        rows = [self.rows[0]]
        for k in range(1150):
            rows.append(dict(id=f'r{k}', kind='reprint', text='AI', parents=[rows[-1]['id']]))
        x = audit(rows)
        self.assertEqual(x['records'][-1]['source_ancestors'], ['tech-origin'])
        self.assertAlmostEqual(sum(x['weights']['each_record_naive'].values()), 1)
        data = subprocess.check_output([sys.executable, '-B', '-m',
                                        'foresight_evidence_audit', str(DEMO)])
        self.assertEqual(json.loads(data)['eligible_sources'], 4)
