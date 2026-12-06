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
