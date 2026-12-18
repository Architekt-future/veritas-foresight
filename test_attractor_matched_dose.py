import unittest

from experiments.attractor_matched_dose import WINDOWS, evaluate


class MatchedDoseTest(unittest.TestCase):
    def test_equal_nonzero_dose_and_common_end_of_intervention(self):
        self.assertFalse(WINDOWS["frozen"])
        for arm in ("early", "delayed", "spread"):
            self.assertEqual(len(WINDOWS[arm]), 12)
            self.assertTrue(WINDOWS[arm] <= set(range(1, 25)))
        self.assertFalse(WINDOWS["early"] & WINDOWS["delayed"])

    def test_paired_contrast_and_no_effect_before_late_exposure(self):
        result = evaluate(seeds=20, replays=1)
        self.assertGreater(result["trajectories"], 0)
        row, = result["replays"]
        self.assertEqual(row["counts"][12]["delayed"], row["counts"][12]["frozen"])
        self.assertEqual(row["paired_ever"][12]["delayed:frozen"],
                         {"left_only": 0, "right_only": 0})
        for h, comparisons in row["paired_ever"].items():
            for pair, c in comparisons.items():
                a, b = pair.split(":")
                counts = row["counts"][h]
                self.assertEqual(c["left_only"] - c["right_only"],
                                 counts[a]["ever"] - counts[b]["ever"])

    def test_seed_block_is_explicit_and_preserves_early_negative_control(self):
        result = evaluate(seeds=20, replays=1, seed_start=200)
        self.assertEqual((result["seed_start"], result["seeds"]), (200, 20))
        self.assertGreater(result["trajectories"], 0)
        row, = result["replays"]
        self.assertEqual(row["paired_ever"][12]["delayed:frozen"],
                         {"left_only": 0, "right_only": 0})
        with self.assertRaises(ValueError):
            evaluate(seed_start=-1)
