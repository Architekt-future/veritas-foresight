from unittest import TestCase

from experiments.anchor_integrity import ArchiveRecord
from experiments.archive_redundancy import experiment, recover
from experiments.memory_audit import Case, review


class ArchiveRedundancyTests(TestCase):
    def setUp(self):
        self.case = Case(1, -1, 100, 105, .9)
        self.good = ArchiveRecord(7, 100)
        self.stale = ArchiveRecord(7, 110)
        self.expected = self.good.fingerprint()

    def test_backup_recovers_after_missing_or_stale_primary(self):
        raw = review(self.case, 'raw', 'blind', 'unique', 0)
        for primary in (None, self.stale):
            result, source = recover(self.case, self.expected,
                                     [('primary', primary), ('backup', self.good)])
            self.assertEqual(source, 'backup')
            self.assertEqual(result, raw)

    def test_two_valid_copies_are_counted_once(self):
        result, source = recover(self.case, self.expected,
                                 [('primary', self.good), ('backup', self.good)])
        self.assertEqual(source, 'primary')
        self.assertEqual(result, review(self.case, 'raw', 'blind', 'unique', 0))
        self.assertEqual(result['admitted_independent_sources'], 2)  # early + late

    def test_shared_fault_does_not_create_backup_value(self):
        report = experiment(1000, 301, .2)
        self.assertEqual(report, experiment(1000, 301, .2))
        arms = report['arms']
        self.assertEqual(arms['fully_shared']['unresolved'], arms['primary_only']['unresolved'])
        self.assertEqual(arms['fully_shared']['correct'], arms['primary_only']['correct'])
        self.assertEqual(arms['fully_shared']['recovered_by_backup'], 0)
        self.assertLess(arms['independent']['unresolved'], arms['half_shared']['unresolved'])
        self.assertLess(arms['half_shared']['unresolved'], arms['fully_shared']['unresolved'])

    def test_no_faults_matches_raw_and_all_faults_never_join(self):
        clean = experiment(100, 301, 0)
        self.assertTrue(all(a['disagrees_with_raw'] == 0 for a in clean['arms'].values()))
        dirty = experiment(100, 301, 1)
        self.assertTrue(all(a['unresolved'] == 100 for a in dirty['arms'].values()))
