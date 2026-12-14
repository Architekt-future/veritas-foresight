"""Measure path dependence and correction resistance in the offline Foresight simulator."""
import argparse
import json
from math import fsum
import random
from statistics import median

from experiments.feedback_ablation import AuditEngine
from experiments.order_audit import GREEN, TECH, leader, setup, trial
from foresight_feedback_audit import FEEDBACK_NOISE

DOSES = (1, 2, 4, 8, 16, 32)
MODES = ("no_feedback", "freeze_after_history", "feedback_on")


def challenge(weights, mode, target, dose, seed, steps, settings, *, feedback_steps=None):
    """An optional post-correction step set overrides the fixed feedback mode."""
    _, _, neutral, symmetric = settings
    rng = random.Random(0)
    engine = AuditEngine(rng=rng)
    for future in engine.futures:
        future.probability = weights[future.name]
    engine.active_scores = {**neutral, target: dose}
    engine.apply_argument("", noise=0, temperature=1)
    schedule = random.Random(seed ^ 0x640063)
    history = [{f.name: f.probability for f in engine.futures}]
    for step in range(1, steps + 1):
        rng.seed(schedule.getrandbits(64))
        selected = engine.collapse()
        active = mode == "feedback_on" if feedback_steps is None else step in feedback_steps
        engine.active_scores = symmetric[selected.name] if active else neutral
        rng.seed(schedule.getrandbits(64))
        engine.apply_argument("", noise=FEEDBACK_NOISE, temperature=1)
        history.append({f.name: f.probability for f in engine.futures})
    return history


def evaluate(seeds=200, delay=10, settle=6, follow=12, doses=DOSES):
    if seeds < 1 or delay < 0 or settle < 1 or follow < 1 or not doses or any(d < 1 for d in doses):
        raise ValueError("Invalid calibration design")
    cfg = setup()
    before = {}
    out = {}
    for mode in MODES:
        prefix = "noise_only" if mode == "no_feedback" else "symmetric"
        histories = [[trial(order, prefix, seed, delay, delay + settle, cfg)
                      for order in ("AB", "BA")] for seed in range(seeds)]
        before[mode] = sum(leader(a) != leader(b) for a, b in histories)
        out[mode] = {}
        for dose in doses:
            divergent, target_both, relapsed, immediate = 0, 0, 0, 0
            distances = []
            for seed, pair in enumerate(histories):
                # Apply the same pulse to both histories; balance its direction across seeds.
                target = TECH if seed % 2 == 0 else GREEN
                a, b = [challenge(w, mode, target, dose, seed, follow, cfg) for w in pair]
                divergent += leader(a[-1]) != leader(b[-1])
                target_both += leader(a[-1]) == leader(b[-1]) == (target,)
                distances.append(50 * fsum(abs(a[-1][n] - b[-1][n]) for n in a[-1]))
                for original, path in zip(pair, (a, b)):
                    if leader(path[0]) != (target,) or leader(original) == (target,):
                        continue
                    immediate += 1
                    relapsed += leader(path[-1]) == leader(original)
            out[mode][dose] = dict(divergent_pairs=divergent, corrected_both=target_both,
                                   immediate_switches=immediate, returned_to_prior=relapsed,
                                   median_distance_pp=median(distances))
    return dict(seeds=seeds, delay=delay, settle=settle, follow=follow,
                divergence_before=before, correction_target="alternates by seed",
                modes=out)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--seeds", type=int, default=200)
    parser.add_argument("--delay", type=int, default=10)
    parser.add_argument("--settle", type=int, default=6)
    parser.add_argument("--follow", type=int, default=12)
    args = parser.parse_args()
    print(json.dumps(evaluate(args.seeds, args.delay, args.settle, args.follow), indent=2))


if __name__ == "__main__":
    main()
