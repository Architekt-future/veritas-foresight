"""Offline ablation of unequal self-reinforcement and cross-scenario feedback."""
import argparse
from collections import Counter
import json
from math import exp, log
import random
from statistics import mean, median

from foresight_engine import ForesightEngine
from foresight_feedback_audit import FEEDBACK_NOISE

THESIS = 'AI and automation will erode human oversight.'
ARMS = {
    # self rule, retain cross-scenario feedback
    'original': ('natural', True),
    'equal_mean': ('equal', True),
    'no_cross': ('natural', False),
    'equal_mean_no_cross': ('equal', False),
    'constant_no_cross': ('constant', False),
    'noise_only': ('none', False),
}


def calibration():
    engine = ForesightEngine()
    table = {}
    centers = {}
    for selected in engine.futures:
        rows = []
        for keyword in selected.keywords:
            for text in engine.feedback_templates(selected, keyword):
                scores = {f.name: engine.calculate_resonance(f, text)
                          for f in engine.futures}
                table[selected.name, text] = scores
                rows.append(log(scores[selected.name]))
        centers[selected.name] = exp(mean(rows))
    return table, centers, exp(mean(log(x) for x in centers.values()))


def adjusted_scores(raw, selected, centers, common, arm):
    own, keep_cross = ARMS[arm]
    scores = dict(raw) if keep_cross else dict.fromkeys(raw, 1.0)
    if own == 'natural':
        scores[selected] = raw[selected]
    elif own == 'equal':
        scores[selected] = raw[selected] * common / centers[selected]
    elif own == 'constant':
        scores[selected] = common
    return scores


class AuditEngine(ForesightEngine):
    active_scores = None

    def calculate_resonance(self, future, argument, field_context=None, headlines=None):
        if self.active_scores is not None:
            return self.active_scores[future.name]
        return super().calculate_resonance(future, argument, field_context, headlines)


def run(arm, seed, steps, calibrated, argument=THESIS):
    table, centers, common = calibrated
    schedule = random.Random(seed)
    rng = random.Random(0)
    engine = AuditEngine(rng=rng)
    engine.apply_argument(argument, [], noise=0, temperature=1)
    for _ in range(steps):
        selection_seed, wording_seed, noise_seed = (schedule.getrandbits(64) for _ in range(3))
        rng.seed(selection_seed)
        selected = engine.collapse()
        rng.seed(wording_seed)
        text = engine.generate_feedback(selected)
        raw = table[selected.name, text]
        engine.active_scores = adjusted_scores(raw, selected.name, centers, common, arm)
        rng.seed(noise_seed)
        engine.apply_argument(text, [], noise=FEEDBACK_NOISE, temperature=1)
    return {f.name: f.probability for f in engine.futures}


def summarize(n, steps):
    data = calibration()
    _, centers, common = data
    summary = {}
    for arm in ARMS:
        weights = [run(arm, seed, steps, data) for seed in range(n)]
        peaks = [max(row.values()) for row in weights]
        summary[arm] = {
            'winners': dict(Counter(max(row, key=row.get) for row in weights)),
            'median_peak': median(peaks),
            'peak_at_least_80_pct': sum(p >= .8 for p in peaks),
        }
    return {
        'argument': THESIS, 'seeds': n, 'steps': steps, 'own_geometric_means': centers,
        'common_geometric_mean': common, 'arms': summary,
    }


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--seeds', type=int, default=1000)
    parser.add_argument('--steps', type=int, default=20)
    args = parser.parse_args()
    if args.seeds < 1 or args.steps < 1:
        parser.error('seeds and steps must be positive')
    print(json.dumps(summarize(args.seeds, args.steps), indent=2))
