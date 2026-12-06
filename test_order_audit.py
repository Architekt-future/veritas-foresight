from math import prod
from unittest import TestCase

from experiments.order_audit import (
    B, A, GREEN, MODES, TECH, leader, setup, trial,
)


class OrderAuditTests(TestCase):
    def setUp(self):
        self.cfg = setup()

    def compare_same(self, mode, delay):
        for seed in (0, 4, 17, 779):
            a, b = [trial(order, mode, seed, delay, 20, self.cfg) for order in ('AB', 'BA')]
            self.assertEqual(leader(a), leader(b))
            for name in a:
                self.assertAlmostEqual(a[name], b[name], places=12)

    def test_simultaneous_packets_do_not_depend_on_order(self):
        for mode in MODES:
            self.compare_same(mode, 0)

    def test_delayed_packets_commute_without_feedback(self):
        for delay in (1, 5, 10, 19):
            self.compare_same('noise_only', delay)

    def test_packet_strength_is_balanced(self):
        raw = self.cfg[0]
        self.assertEqual(prod(raw[x][TECH] for x in A), prod(raw[x][GREEN] for x in B))
        self.assertGreater(prod(raw[x][TECH] for x in A), 1)
        for packet, expected in ((A, TECH), (B, GREEN)):
            for x in packet:
                self.assertTrue(all(v == 1 for k,v in raw[x].items() if k != expected))

    def test_feedback_can_change_outcome(self):
        for mode in ('native', 'symmetric'):
            flips = 0
            for seed in range(25):
                a, b = [trial(order, mode, seed, 10, 20, self.cfg) for order in ('AB', 'BA')]
                flips += leader(a) != leader(b)
            self.assertGreater(flips, 0)
