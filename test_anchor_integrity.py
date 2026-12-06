from unittest import TestCase

from experiments.anchor_integrity import ArchiveRecord, experiment, read_anchor
from experiments.memory_audit import Case, review


class AnchorIntegrityTests(TestCase):
    def setUp(self):
        self.case = Case(1, -1, 100, 105, .9)
        self.original = ArchiveRecord(7, 100)
        self.expected = self.original.fingerprint()

    def test_exact_record_reproduces_raw(self):
        result, status = read_anchor(self.case, self.expected, self.original, verify=True)
        self.assertEqual(status, 'accepted')
        self.assertEqual(result, review(self.case, 'raw', 'blind', 'unique', 0))

    def test_same_slot_with_wrong_timestamp_can_invert_late_signal(self):
        stale = ArchiveRecord(7, 110)
        naive, status = read_anchor(self.case, self.expected, stale, verify=False)
        self.assertEqual(status, 'accepted')
        self.assertTrue(naive['joined'])
        self.assertEqual(naive['label'], -1)
        guarded, status = read_anchor(self.case, self.expected, stale, verify=True)
        self.assertEqual(status, 'mismatch')
        self.assertFalse(guarded['joined'])
        self.assertLess(naive['p_positive'], guarded['p_positive'])

    def test_wrong_key_and_missing_record_are_distinct(self):
        _, status = read_anchor(self.case, self.expected, ArchiveRecord(8, 100), verify=True)
        self.assertEqual(status, 'mismatch')
        result, status = read_anchor(self.case, self.expected, None, verify=True)
        self.assertEqual(status, 'missing')
        self.assertFalse(result['joined'])

    def test_paired_control_and_fault_detection(self):
        clean = experiment(100, 301, 0)
        self.assertEqual(len({tuple(m.items()) for m in clean['arms'].values()}), 1)
        dirty = experiment(100, 301, 1)
        self.assertEqual(dirty, experiment(100, 301, 1))
        self.assertEqual(dirty['arms']['availability_only']['joined'], 100)
        self.assertEqual(dirty['arms']['content_bound']['joined'], 0)
        self.assertEqual(dirty['arms']['content_bound']['rejected_mismatches'], 100)
