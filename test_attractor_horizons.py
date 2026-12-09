import unittest

from experiments.attractor_audit import evaluate as calibration
from experiments.attractor_horizons import evaluate, path_metrics


class AttractorHorizonsTest(unittest.TestCase):
    def test_transient_return_and_tie_are_distinct(self):
        old = {"old": .8, "new": .2}
        new = {"old": .2, "new": .8}
        tie = {"old": .5, "new": .5}
        self.assertEqual(path_metrics(old, [new, tie, old, new], "new", (1, 2, 3)),
                         {1: (0, 0), 2: (1, 1), 3: (0, 1)})
        self.assertIsNone(path_metrics(tie, [new, old], "new", (1,)))

    def test_matched_cohorts_and_endpoint_reproduce_calibration(self):
        base = calibration(seeds=24, follow=12, doses=(4,))
        sweep = evaluate(seeds=24, horizons=(12, 24))
        self.assertEqual(sweep["modes"]["feedback_on"]["immediate_switches"],
                         sweep["modes"]["freeze_after_history"]["immediate_switches"])
        for mode, result in sweep["modes"].items():
            earlier = base["modes"][mode][4]
            self.assertEqual(result["immediate_switches"], earlier["immediate_switches"])
            a, b = result["horizons"].values()
            self.assertEqual(a["at_end"], earlier["returned_to_prior"])
            self.assertLessEqual(a["at_end"], a["ever"])
            self.assertLessEqual(a["ever"], b["ever"])

    def test_rejects_non_increasing_checkpoints(self):
        with self.assertRaises(ValueError):
            evaluate(horizons=(12, 12))


if __name__ == "__main__":
    unittest.main()
