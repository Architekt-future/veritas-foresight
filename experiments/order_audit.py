"""Paired test of arrival order in Foresight. All input packets are synthetic."""
import argparse
from collections import Counter
import json
from math import fsum
import random
from statistics import median

from experiments.feedback_ablation import AuditEngine, calibration
from foresight_engine import ForesightEngine
from foresight_feedback_audit import FEEDBACK_NOISE

A = ('AI and automation expand.', 'Neural model adoption increases.')
B = ('Solar and renewable investment rises.', 'Carbon and climate measurements improve.')
TECH, GREEN = 'Tech-Acceleration', 'Green-Symbiosis'
PACKETS = {'A': A, 'B': B}
FAVORED = {'A': TECH, 'B': GREEN}
MODES = ('noise_only', 'native', 'symmetric')
DELAYS = (0, 1, 5, 10, 19)


def setup():
    engine = ForesightEngine()
    table = {text: {f.name: engine.calculate_resonance(f, text)
                    for f in engine.futures}
             for packet in PACKETS.values() for text in packet}
    feedback, _, common = calibration()
    neutral = dict.fromkeys((f.name for f in engine.futures), 1.0)
    symmetric = {name: {**neutral, name: common} for name in neutral}
    return table, feedback, neutral, symmetric


def trial(order, mode, seed, delay, steps, settings):
    if order not in ('AB', 'BA') or mode not in MODES or not 0 <= delay < steps:
        raise ValueError('invalid order, mode or delay')
    external, feedback, neutral, symmetric = settings
    rng = random.Random(0)
    schedule = random.Random(seed)
    engine = AuditEngine(rng=rng)
    for i in range(steps):
        # Both packets are scored before any selection at delay 0.
        packets = ([order[0]] if i == 0 else []) + ([order[1]] if i == delay else [])
        for packet in packets:
            for text in PACKETS[packet]:
                engine.active_scores = external[text]
                engine.apply_argument(text, noise=0, temperature=1)
        selection_seed, wording_seed, noise_seed = (schedule.getrandbits(64) for _ in range(3))
        if mode == 'noise_only':
            engine.active_scores = neutral
        else:
            rng.seed(selection_seed)
            f = engine.collapse()
            if mode == 'native':
                rng.seed(wording_seed)
                text = engine.generate_feedback(f)
                engine.active_scores = feedback[f.name, text]
            else:
                engine.active_scores = symmetric[f.name]
        rng.seed(noise_seed)
        engine.apply_argument('', noise=FEEDBACK_NOISE, temperature=1)
    return {f.name: f.probability for f in engine.futures}


def leader(weights):
    top = max(weights.values())
    return tuple(n for n, value in weights.items() if abs(value - top) <= 1e-12)


def evaluate(seeds, steps, delays):
    cfg = setup()
    results = {}
    for delay in delays:
        results[delay] = {}
        for mode in MODES:
            winners = {k: Counter() for k in ('AB', 'BA')}
            distances, flips, favored = [], 0, {}
            for seed in range(seeds):
                a, b = [trial(order, mode, seed, delay, steps, cfg) for order in ('AB', 'BA')]
                x, y = leader(a), leader(b)
                for order, names in [('AB', x), ('BA', y)]:
                    winners[order][' = '.join(names)] += 1
                flips += x != y
                distances.append(50 * fsum(abs(a[n] - b[n]) for n in a))
            for order, counts in winners.items():
                favored[order] = counts[FAVORED[order[0]]]
            results[delay][mode] = {
                'leader_flips': flips,
                'median_weight_redistributed_pp': median(distances),
                'first_packet_scenario_wins': favored,
                'winners': {k: dict(v) for k, v in winners.items()},
            }
    return {'seeds': seeds, 'steps': steps, 'packets': PACKETS,
            'external_multipliers': cfg[0], 'delays': results}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--seeds', type=int, default=1000)
    parser.add_argument('--steps', type=int, default=20)
    parser.add_argument('--delays', type=int, nargs='+', default=DELAYS)
    args = parser.parse_args()
    if args.seeds < 1 or args.steps < 1 or any(not 0 <= d < args.steps for d in args.delays):
        parser.error('need positive seeds/steps and 0 <= delays < steps')
    print(json.dumps(evaluate(args.seeds, args.steps, args.delays), indent=2))


if __name__ == '__main__':
    main()
