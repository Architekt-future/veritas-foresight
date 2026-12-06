from random import Random
from unittest import TestCase

from experiments.memory_audit import Case, experiment, make_case, review


class MemoryAuditTests(TestCase):
    def setUp(self):
        self.counterexample = Case(truth=1, early=-1, archive_anchor=100,
                                   delayed_time=105, gate_draw=.9)

    def test_retrieval_repairs_information_loss(self):
        c = self.counterexample
        raw = review(c, 'raw', 'blind', 'unique', 3)
        self.assertEqual(raw['label'], 1)
        self.assertEqual(raw, review(c, 'linked', 'blind', 'unique', 3))
        flat = review(c, 'summary', 'blind', 'unique', 3)
        unavailable = review(c, 'linked', 'blind', 'unique', 3, archive_available=False)
        self.assertEqual(flat, unavailable)
        self.assertEqual(flat['disposition'], 'missing_anchor')

    def test_evaluator_can_block_a_retrieved_record(self):
        vis = review(self.counterexample, 'linked', 'label_visible', 'unique', 3)
        self.assertTrue(vis['joined'])
        self.assertEqual(vis['disposition'], 'rejected_conflict')
        self.assertEqual(vis['label'], -1)

    def test_recounting_does_not_create_new_sources(self):
        a = review(self.counterexample, 'raw', 'blind', 'recount_summary', 3)
        self.assertEqual(a['disposition'], 'admitted')
        self.assertEqual(a['admitted_independent_sources'], 2)
        self.assertEqual(a['early_counted_votes'], 4)
        self.assertEqual(a['label'], -1)

    def test_experiment_is_paired_and_deterministic(self):
        a = experiment(50, 301, 3)
        self.assertEqual(a, experiment(50, 301, 3))
        self.assertEqual(len(a['arms']), 12)
        self.assertEqual(len({x['initially_wrong'] for x in a['arms']}), 1)
        for x in a['arms']:
            self.assertEqual(x['initially_wrong'] + x['initially_right'], a['n'])

    def test_evaluator_does_not_read_truth(self):
        c = self.counterexample
        opposite = Case(-c.truth, c.early, c.archive_anchor, c.delayed_time, c.gate_draw)
        self.assertEqual(review(c, 'raw', 'blind', 'unique', 3),
                         review(opposite, 'raw', 'blind', 'unique', 3))
