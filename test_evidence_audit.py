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

    def test_dependency_group_can_flip_leader_when_all_pairs_miss(self):
        fixture = DEMO.with_name('evidence_group_demo.json')
        group_file = DEMO.with_name('evidence_dependency_groups.json')
        rows = json.loads(fixture.read_text())
        groups = json.loads(group_file.read_text())
        raw = subprocess.check_output([sys.executable, '-B', '-m',
                                       'foresight_evidence_audit', str(fixture),
                                       '--pairs', '--groups', str(group_file)])
        result = json.loads(raw)
        self.assertFalse(any(row['leader_changed'] for row in result['leave_one_source_out']))
        self.assertFalse(any(row['leader_changed'] for row in result['leave_two_sources_out']))
        sensitivity = result['dependency_group_sensitivity']
        self.assertEqual(sensitivity['not_covered_source_ids'], ['filing'])
        group = sensitivity['groups'][0]
        self.assertTrue(group['leader_changed'])
        self.assertFalse(group['prior_only'])
        self.assertEqual(group['remaining_source_count'], 1)
        self.assertEqual(group['leaders'], ['Control-Consolidation'])
        self.assertEqual(group['weights'], audit([rows[3]])['weights']['source_only'])
        self.assertNotIn('dependency_group_sensitivity', audit(rows))
        self.assertEqual(result['weights'], audit(rows)['weights'])
        self.assertEqual(sensitivity, audit(list(reversed(rows)),
                         dependency_groups=groups)['dependency_group_sensitivity'])
        self.assertEqual(sensitivity, audit(rows[:-1],
                         dependency_groups=groups)['dependency_group_sensitivity'])

    def test_overlapping_groups_are_independent_sensitivity_cases(self):
        rows = self.rows[:4]
        ids = [row['id'] for row in rows]
        groups = [dict(id='second', source_ids=ids[1:3]),
                  dict(id='first', source_ids=ids[:2]),
                  dict(id='all', source_ids=ids)]
        result = audit(rows, dependency_groups=groups)['dependency_group_sensitivity']
        self.assertEqual(result, audit(rows, dependency_groups=list(reversed(groups)))
                         ['dependency_group_sensitivity'])
        self.assertEqual(result['not_covered_source_ids'], [])
        for group in result['groups']:
            remaining = [row for row in rows if row['id'] not in group['removed_sources']]
            if not remaining:
                self.assertTrue(group['prior_only'])
                self.assertEqual(group['remaining_source_count'], 0)
                self.assertEqual(len(group['leaders']), 5)
                for weight in group['weights'].values():
                    self.assertAlmostEqual(weight, 0.2)
            else:
                self.assertFalse(group['prior_only'])
                self.assertEqual(group['weights'], audit(remaining)['weights']['source_only'])
        no_groups = audit(rows, dependency_groups=[])['dependency_group_sensitivity']
        self.assertEqual(no_groups, {'groups': [], 'not_covered_source_ids': sorted(ids)})

    def test_dependency_groups_reject_ambiguous_or_non_source_members(self):
        source = self.rows[0]['id']
        reprint = self.rows[-1]['id']
        invalid = [
            ({}, 'must be an array'),
            ([dict(id=' ', source_ids=[source])], 'nonblank id'),
            ([dict(id='g', source_ids=[])], 'non-empty array'),
            ([dict(id='g', source_ids=[source, source])], 'duplicate source id'),
            ([dict(id='g', source_ids=['absent'])], 'not a declared source'),
            ([dict(id='g', source_ids=[reprint])], 'not a declared source'),
            ([dict(id='g', source_ids=[source]), dict(id=' g ', source_ids=[source])],
             'duplicate dependency group'),
            ([dict(id=str(n), source_ids=[source]) for n in range(101)], 'at most 100'),
        ]
        for groups, message in invalid:
            with self.subTest(message=message):
                with self.assertRaisesRegex(ValueError, message):
                    audit(self.rows, dependency_groups=groups)

    def test_joint_overlapping_groups_recompute_once_per_source(self):
        fixture = DEMO.with_name('evidence_group_demo.json')
        group_file = DEMO.with_name('evidence_group_overlap.json')
        rows = json.loads(fixture.read_text())
        groups = json.loads(group_file.read_text())
        raw = subprocess.check_output([sys.executable, '-B', '-m',
                                       'foresight_evidence_audit', str(fixture),
                                       '--pairs', '--groups', str(group_file), '--group-pairs'])
        result = json.loads(raw)
        self.assertFalse(any(row['leader_changed'] for row in result['leave_two_sources_out']))
        self.assertFalse(any(row['leader_changed'] for row in result['dependency_group_sensitivity']['groups']))
        pair, = result['dependency_group_pair_sensitivity']
        self.assertEqual(pair['removed_sources'], ['field', 'grid', 'lab'])
        self.assertEqual(pair['shared_sources'], ['grid'])
        self.assertEqual(pair['remaining_source_count'], 1)
        self.assertEqual(pair['weights'], audit([rows[3]])['weights']['source_only'])
        self.assertEqual(pair['leaders'], ['Control-Consolidation'])
        self.assertTrue(pair['missed_by_single_group_removals'])
        self.assertFalse(pair['prior_only'])
        self.assertEqual(result['weights'], audit(rows)['weights'])
        self.assertEqual(result['dependency_group_pair_sensitivity'],
                         audit(list(reversed(rows[:-1])), dependency_groups=list(reversed(groups)),
                               group_pair_sensitivity=True)['dependency_group_pair_sensitivity'])
        self.assertNotIn('dependency_group_pair_sensitivity', audit(rows, dependency_groups=groups))

    def test_group_pairs_prior_only_and_duplicate_membership_not_double_counted(self):
        rows = self.rows[:4]
        ids = [row['id'] for row in rows]
        groups = [dict(id='a', source_ids=ids[:2]), dict(id='b', source_ids=ids[:2]),
                  dict(id='c', source_ids=ids[2:])]
        pairs = audit(rows, dependency_groups=groups,
                      group_pair_sensitivity=True)['dependency_group_pair_sensitivity']
        self.assertEqual(len(pairs), 3)
        duplicate = pairs[0]
        self.assertEqual(duplicate['group_ids'], ['a', 'b'])
        self.assertEqual(duplicate['weights'], audit(rows[2:])['weights']['source_only'])
        self.assertFalse(duplicate['missed_by_single_group_removals'])
        for pair in pairs[1:]:
            self.assertTrue(pair['prior_only'])
            self.assertEqual(pair['remaining_source_count'], 0)
            self.assertEqual(pair['shared_sources'], [])
            self.assertEqual(len(pair['leaders']), 5)
            for weight in pair['weights'].values():
                self.assertAlmostEqual(weight, 0.2)

    def test_group_pair_bounds_and_required_declarations(self):
        with self.assertRaisesRegex(ValueError, 'requires declared dependency groups'):
            audit(self.rows, group_pair_sensitivity=True)
        source = self.rows[0]['id']
        groups = [dict(id=str(n), source_ids=[source]) for n in range(41)]
        with self.assertRaisesRegex(ValueError, 'at most 40 groups'):
            audit(self.rows, dependency_groups=groups, group_pair_sensitivity=True)
        for group_list in ([], groups[:1]):
            self.assertEqual(audit(self.rows, dependency_groups=group_list,
                                   group_pair_sensitivity=True)['dependency_group_pair_sensitivity'], [])

    def test_minimum_sets_find_three_removals_without_declared_groups(self):
        fixture = DEMO.with_name('evidence_group_demo.json')
        rows = json.loads(fixture.read_text())
        raw = subprocess.check_output([sys.executable, '-B', '-m',
                                       'foresight_evidence_audit', str(fixture), '--minimum-removals'])
        report = json.loads(raw)
        result = report['minimum_removal_sensitivity']
        self.assertEqual(result['status'], 'FOUND')
        self.assertEqual(result['minimum_removed_count'], 3)
        self.assertEqual(result['tested_layers'], [
            {'removed_count': 1, 'tested': 4, 'changed': 0},
            {'removed_count': 2, 'tested': 6, 'changed': 0},
            {'removed_count': 3, 'tested': 4, 'changed': 1}])
        example, = result['minimal_examples']
        self.assertEqual(example['removed_sources'], ['field', 'grid', 'lab'])
        self.assertEqual(example['remaining_sources'], ['filing'])
        self.assertEqual(example['weights'], audit([rows[3]])['weights']['source_only'])
        self.assertEqual(example['leaders'], ['Control-Consolidation'])
        self.assertEqual(example['original_leaders_retained'], [])
        self.assertEqual(report['weights'], audit(rows)['weights'])
        self.assertNotIn('minimum_removal_sensitivity', audit(rows))
        self.assertEqual(result, audit(list(reversed(rows[:-1])), minimum_removals=True)
                         ['minimum_removal_sensitivity'])

    def test_minimum_sets_complete_layer_with_tied_baseline(self):
        rows = [dict(id='a', kind='source', origin='a', text='Solar.'),
                dict(id='b', kind='source', origin='b', text='Surveillance.')]
        result = audit(rows, minimum_removals=True)['minimum_removal_sensitivity']
        self.assertEqual(result['minimum_removed_count'], 1)
        self.assertEqual(result['tested_layers'], [{'removed_count': 1, 'tested': 2, 'changed': 2}])
        self.assertEqual([x['removed_sources'] for x in result['minimal_examples']], [['a'], ['b']])
        self.assertEqual([x['original_leaders_retained'] for x in result['minimal_examples']],
                         [['Control-Consolidation'], ['Green-Symbiosis']])

    def test_minimum_sets_stable_and_prior_only_are_distinct(self):
        rows = [dict(id=str(n), kind='source', origin=f'synthetic-{n}', text='Solar.')
                for n in range(12)]
        result = audit(rows, minimum_removals=True)['minimum_removal_sensitivity']
        self.assertEqual(result['status'], 'NO_CHANGE_WITH_EVIDENCE_REMAINING')
        self.assertIsNone(result['minimum_removed_count'])
        self.assertEqual(sum(layer['tested'] for layer in result['tested_layers']), 4094)
        self.assertEqual(result['minimal_examples'], [])
        self.assertTrue(result['prior_only']['leader_changed'])
        self.assertEqual(len(result['prior_only']['leaders']), 5)
        with self.assertRaisesRegex(ValueError, 'at most 12'):
            audit(rows + [dict(id='13', kind='source', origin='extra', text='Solar.')],
                  minimum_removals=True)
        single = audit(rows[:1], minimum_removals=True)['minimum_removal_sensitivity']
        self.assertEqual(single['status'], 'NO_CHANGE_WITH_EVIDENCE_REMAINING')
        self.assertEqual(single['tested_layers'], [])
        empty = audit([dict(id='u', kind='unknown', text='Solar.')], minimum_removals=True)
        self.assertEqual(empty['minimum_removal_sensitivity']['status'], 'NO_ELIGIBLE_SOURCES')
        self.assertFalse(empty['minimum_removal_sensitivity']['prior_only']['leader_changed'])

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
