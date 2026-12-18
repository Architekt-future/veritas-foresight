"""Compare equal numbers of post-correction feedback steps at different times."""
import argparse
import json

from experiments.attractor_audit import challenge
from experiments.attractor_horizons import path_metrics
from experiments.attractor_replays import GOLDEN
from experiments.order_audit import GREEN, TECH, leader, setup, trial


HORIZONS = (12, 24, 96)
WINDOWS = {
    "frozen": frozenset(),
    "early": frozenset(range(1, 13)),
    "delayed": frozenset(range(13, 25)),
    "spread": frozenset(range(1, 24, 2)),
}


def evaluate(seeds=200, replays=8, seed_start=0):
    if seed_start < 0 or seeds < 1 or seed_start + seeds > GOLDEN or replays < 1:
        raise ValueError("need positive seeds and replays within the seed range")
    cfg = setup()
    cohort = []
    for seed in range(seed_start, seed_start + seeds):
        target = TECH if seed % 2 == 0 else GREEN
        for order in ("AB", "BA"):
            weights = trial(order, "symmetric", seed, 10, 16, cfg)
            zero = challenge(weights, "freeze_after_history", target, 4, seed, 0, cfg)
            if path_metrics(weights, zero, target, (0,)) is not None:
                cohort.append((seed, target, weights, leader(weights)))
    replays_out = []
    contrasts = (("early", "delayed"), ("spread", "delayed"), ("early", "frozen"),
                 ("delayed", "frozen"), ("spread", "frozen"))
    for replay in range(replays):
        counts = {h: {arm: {"ever": 0, "at_step": 0} for arm in WINDOWS}
                  for h in HORIZONS}
        pairs = {h: {f"{a}:{b}": {"left_only": 0, "right_only": 0}
                     for a, b in contrasts} for h in HORIZONS}
        for seed, target, weights, old in cohort:
            flags = {}
            for name, window in WINDOWS.items():
                path = challenge(weights, "freeze_after_history", target, 4,
                                 seed + GOLDEN * replay, HORIZONS[-1], cfg,
                                 feedback_steps=window)
                hits = [leader(state) == old for state in path]
                flags[name] = {h: any(hits[1:h + 1]) for h in HORIZONS}
                for h in HORIZONS:
                    counts[h][name]["ever"] += flags[name][h]
                    counts[h][name]["at_step"] += hits[h]
            for h in HORIZONS:
                for a, b in contrasts:
                    row = pairs[h][f"{a}:{b}"]
                    row["left_only"] += flags[a][h] and not flags[b][h]
                    row["right_only"] += flags[b][h] and not flags[a][h]
        replays_out.append({"counts": counts, "paired_ever": pairs})
    return {"seeds": seeds, "seed_start": seed_start, "trajectories": len(cohort),
            "windows": {k: sorted(v) for k, v in WINDOWS.items()}, "replays": replays_out}


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--seeds", type=int, default=200)
    parser.add_argument("--seed-start", type=int, default=0)
    parser.add_argument("--replays", type=int, default=8)
    args = parser.parse_args()
    try:
        result = evaluate(**vars(args))
    except ValueError as exc:
        parser.error(str(exc))
    print(json.dumps(result, indent=2))
