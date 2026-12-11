import unittest

from experiments.attractor_horizons import evaluate as horizons
from experiments.attractor_replays import evaluate


class AttractorReplaysTest(unittest.TestCase):
    def test_replay_zero_matches_original_matched_arms(self):
        original = horizons(seeds=24, horizons=(12, 96))["modes"]
        result = evaluate(seeds=24, replays=1)
        for label, mode in (("active", "feedback_on"), ("frozen", "freeze_after_history")):
            reference = original[mode]
            self.assertEqual(result["trajectories"], reference["immediate_switches"])
            for h, row in result["replays"][0].items():
                self.assertEqual(row[label + "_ever"], reference["horizons"][h]["ever"])
                self.assertEqual(row[label + "_end"], reference["horizons"][h]["at_end"])

    def test_paired_counts_are_coherent_and_replayable(self):
        observed = evaluate(seeds=24, replays=3)
        self.assertEqual(observed, evaluate(seeds=24, replays=3))
        self.assertGreater(observed["trajectories"], 0)
        for replay in observed["replays"]:
            for row in replay.values():
                self.assertLessEqual(row["active_end"], row["active_ever"])
                self.assertLessEqual(row["frozen_end"], row["frozen_ever"])
                self.assertEqual(row["active_ever"] - row["frozen_ever"],
                                 row["active_only"] - row["frozen_only"])
        self.assertNotEqual(observed["replays"][0], observed["replays"][1])

    def test_invalid_size(self):
        for kwargs in ({"seeds": 0}, {"replays": 0}):
            with self.assertRaises(ValueError):
                evaluate(**kwargs)


if __name__ == "__main__":
    unittest.main()
