"""Replay matched corrections with different post-correction random schedules."""
import argparse
import json

from experiments.attractor_audit import challenge
from experiments.attractor_horizons import path_metrics
from experiments.order_audit import GREEN, TECH, setup, trial

HORIZONS = (12, 96)
GOLDEN = 0x9E3779B97F4A7C15


def evaluate(seeds=200, replays=8):
    if not 1 <= seeds < GOLDEN or replays < 1:
        raise ValueError("need positive seeds and replays within the seed range")
    cfg = setup()
    cohort = []
    for seed in range(seeds):
        target = TECH if seed % 2 == 0 else GREEN
        for order in ("AB", "BA"):
            weights = trial(order, "symmetric", seed, 10, 16, cfg)
            zero = challenge(weights, "freeze_after_history", target, 4, seed, 0, cfg)
            if path_metrics(weights, zero, target, (0,)) is not None:
                cohort.append((seed, target, weights))
    rows = []
    for replay in range(replays):
        counts = {h: {key: 0 for key in ("active_ever", "frozen_ever", "active_only",
                                        "frozen_only", "active_end", "frozen_end")}
                  for h in HORIZONS}
        for seed, target, weights in cohort:
            # Keep the original seed on replay 0. Blocks of seed values are
            # disjoint between replays; AB and BA share a schedule within a seed.
            schedule_seed = seed + GOLDEN * replay
            active, frozen = (
                path_metrics(weights, challenge(weights, mode, target, 4, schedule_seed,
                                                 HORIZONS[-1], cfg), target, HORIZONS)
                for mode in ("feedback_on", "freeze_after_history"))
            for h in HORIZONS:
                ae, av = active[h]
                fe, fv = frozen[h]
                c = counts[h]
                c["active_ever"] += av
                c["frozen_ever"] += fv
                c["active_only"] += int(av and not fv)
                c["frozen_only"] += int(fv and not av)
                c["active_end"] += ae
                c["frozen_end"] += fe
        rows.append(counts)
    return dict(seeds=seeds, trajectories=len(cohort), replays=rows)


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
