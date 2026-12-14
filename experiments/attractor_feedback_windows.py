"""Intervene on timing of feedback after an identical successful correction."""
import argparse
import json

from experiments.attractor_audit import challenge
from experiments.attractor_horizons import path_metrics
from experiments.attractor_replays import GOLDEN, HORIZONS
from experiments.order_audit import GREEN, TECH, leader, setup, trial


def evaluate(seeds=200, replays=8):
    if not 1 <= seeds < GOLDEN or replays < 1:
        raise ValueError("need positive seeds and replays within the seed range")
    early, last = HORIZONS
    windows = {
        "neither": range(0),
        "early_only": range(1, early + 1),
        "late_only": range(early + 1, last + 1),
        "both": range(1, last + 1),
    }
    settings = setup()
    cohort = []
    for seed in range(seeds):
        target = TECH if seed % 2 == 0 else GREEN
        for order in ("AB", "BA"):
            weights = trial(order, "symmetric", seed, 10, 16, settings)
            initial = challenge(weights, "freeze_after_history", target, 4, seed, 0, settings)
            if path_metrics(weights, initial, target, (0,)) is not None:
                cohort.append((seed, target, weights, leader(weights)))
    rows = []
    for replay in range(replays):
        row = {mode: dict(early_return=0, first_late_return=0, ever=0, at_end=0)
               for mode in windows}
        for seed, target, weights, old in cohort:
            for mode, window in windows.items():
                path = challenge(weights, "freeze_after_history", target, 4,
                                 seed + GOLDEN * replay, last, settings, feedback_steps=window)
                first = next((i for i, state in enumerate(path) if leader(state) == old), None)
                row[mode]["early_return"] += int(first is not None and first <= early)
                row[mode]["first_late_return"] += int(first is not None and first > early)
                row[mode]["ever"] += int(first is not None)
                row[mode]["at_end"] += int(leader(path[-1]) == old)
        rows.append(row)
    return dict(seeds=seeds, trajectories=len(cohort), horizons=HORIZONS, replays=rows)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--seeds", type=int, default=200)
    parser.add_argument("--replays", type=int, default=8)
    args = parser.parse_args()
    try:
        result = evaluate(**vars(args))
    except ValueError as exc:
        parser.error(str(exc))
    print(json.dumps(result, indent=2))


if __name__ == "__main__":
    main()
