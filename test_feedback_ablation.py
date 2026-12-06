from math import exp, log
from statistics import mean
from unittest import TestCase

from experiments.feedback_ablation import THESIS, adjusted_scores, calibration, run
from foresight_engine import ForesightEngine
from foresight_feedback_audit import run_pair


class FeedbackAblationTests(TestCase):
    def test_matched_reference_arms(self):
        data = calibration()
        for seed in (0, 1, 21, 999):
            baseline = run_pair(THESIS, seed=seed)['trace'][-1]['weights']
            self.assertEqual(run('original', seed, 20, data), baseline['feedback'])
            self.assertEqual(run('noise_only', seed, 20, data), baseline['control'])

    def test_own_geometric_mean_equalized_and_cross_untouched(self):
        table, centers, common = calibration()
        for f in ForesightEngine.DEFAULT_FUTURES:
            x = f.name
            rows = []
            for kw in f.keywords:
                for text in ForesightEngine.feedback_templates(f, kw):
                    raw = table[x, text]
                    observed = adjusted_scores(raw, x, centers, common, 'equal_mean')
                    for other in raw.keys() - {x}:
                        self.assertEqual(raw[other], observed[other])
                    rows.append(observed[x])
            self.assertAlmostEqual(exp(mean(map(log, rows))), common)
