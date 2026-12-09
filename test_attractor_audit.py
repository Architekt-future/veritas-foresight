import unittest
from experiments.attractor_audit import evaluate


class AttractorAuditTest(unittest.TestCase):
    def test_matched_histories_have_no_split_with_feedback_off(self):
        r = evaluate(seeds=24, doses=(1, 8))
        self.assertEqual(r["divergence_before"]["no_feedback"], 0)
        self.assertEqual(r["modes"]["no_feedback"][8]["divergent_pairs"], 0)
        self.assertLess(r["modes"]["no_feedback"][8]["median_distance_pp"], 1e-10)

    def test_same_warm_start_when_freezing_after_history(self):
        r = evaluate(seeds=24, doses=(1, 8))
        self.assertEqual(r["divergence_before"]["freeze_after_history"], r["divergence_before"]["feedback_on"])
        self.assertGreater(r["divergence_before"]["feedback_on"], 0)

    def test_simultaneous_packets_have_no_order_artifact(self):
        r = evaluate(seeds=24, delay=0, doses=(1, 4))
        self.assertEqual(r["divergence_before"], {
            "no_feedback": 0, "freeze_after_history": 0, "feedback_on": 0})
        self.assertEqual(r["modes"]["feedback_on"][4]["divergent_pairs"], 0)


if __name__ == "__main__":
    unittest.main()
