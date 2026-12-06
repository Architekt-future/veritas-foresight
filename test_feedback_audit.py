import json
import random
import subprocess
import sys
import unittest
from unittest.mock import patch

from foresight_engine import ForesightEngine
from foresight_feedback_audit import run_pair


THESIS = 'AI and automation will erode human oversight.'


class FeedbackAuditTests(unittest.TestCase):
    def test_seed_replays_without_global_rng_side_effects(self):
        before = random.getstate()
        a = run_pair(THESIS, steps=5, seed=77, context=['renewable energy'])
        self.assertEqual(a, run_pair(THESIS, steps=5, seed=77, context=['renewable energy']))
        self.assertEqual(before, random.getstate())
        self.assertNotEqual(a['trace'], run_pair(THESIS, steps=5, seed=78)['trace'])

    def test_equal_arms_when_feedback_text_is_blank(self):
        with patch.object(ForesightEngine, 'generate_feedback', return_value=''):
            a = run_pair(THESIS, steps=20, seed=15, context=['renewable energy'])
        for row in a['trace']:
            self.assertEqual(row['selected']['feedback'], row['selected']['control'])
            self.assertEqual(row['weights']['feedback'], row['weights']['control'])
            self.assertTrue(all(delta == 0 for delta in row['feedback_minus_control_pp'].values()))

    def test_same_initial_draw_and_normalized_weights(self):
        a = run_pair(THESIS, steps=20, seed=0)
        self.assertEqual(a['trace'][0]['selected']['feedback'], a['trace'][0]['selected']['control'])
        for row in a['trace']:
            for arm in ('feedback', 'control'):
                self.assertAlmostEqual(sum(row['weights'][arm].values()), 1)
            self.assertAlmostEqual(sum(row['feedback_minus_control_pp'].values()), 0)
        self.assertNotEqual(a['trace'][-1]['weights']['feedback'], a['trace'][-1]['weights']['control'])

    def test_legacy_and_injected_seed_have_same_engine_trajectory(self):
        saved = random.getstate()
        try:
            a = ForesightEngine(seed=42).run(THESIS, steps=5)
        finally:
            random.setstate(saved)
        b = ForesightEngine(seed=42, rng=random.Random()).run(THESIS, steps=5)
        for x, y in zip(a, b):
            self.assertEqual(x.realized_future, y.realized_future)
            self.assertEqual(x.feedback_argument, y.feedback_argument)
            self.assertEqual(x.probabilities_after, y.probabilities_after)

    def test_command_line(self):
        output = subprocess.check_output(
            [sys.executable, '-B', '-m', 'foresight_feedback_audit', THESIS, '--steps', '2'])
        self.assertEqual(len(json.loads(output)['trace']), 2)
        invalid = subprocess.run(
            [sys.executable, '-B', '-m', 'foresight_feedback_audit', THESIS, '--steps', '0'],
            capture_output=True, text=True)
        self.assertEqual(invalid.returncode, 2)
        self.assertIn('steps must be positive', invalid.stderr)


if __name__ == '__main__':
    unittest.main()
