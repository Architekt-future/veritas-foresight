import unittest

from experiments.attractor_feedback_windows import evaluate
from experiments.attractor_replays import evaluate as replay_control


class FeedbackWindowTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.result = evaluate(200, 1)
        cls.control = replay_control(200, 1)

    def test_constant_windows_reproduce_original_controls(self):
        row = self.result["replays"][0]
        short, long = self.result["horizons"]
        control = self.control["replays"][0]
        self.assertEqual(self.result["trajectories"], self.control["trajectories"])
        for mode, old_name in (("both", "active"), ("neither", "frozen")):
            self.assertEqual(row[mode]["early_return"], control[short][old_name + "_ever"])
            self.assertEqual(row[mode]["ever"], control[long][old_name + "_ever"])
            self.assertEqual(row[mode]["at_end"], control[long][old_name + "_end"])

    def test_late_intervention_has_no_effect_on_early_outcome(self):
        row = self.result["replays"][0]
        for a, b in (("both", "early_only"), ("late_only", "neither")):
            self.assertEqual(row[a]["early_return"], row[b]["early_return"])
        for metrics in row.values():
            self.assertEqual(metrics["ever"], metrics["early_return"] + metrics["first_late_return"])
            self.assertLessEqual(metrics["at_end"], metrics["ever"])
