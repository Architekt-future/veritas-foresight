"""Separate transient returns to a prior leader from endpoint returns."""
import argparse
import json

from experiments.attractor_audit import MODES, challenge
from experiments.order_audit import GREEN, TECH, leader, setup, trial


def path_metrics(original, path, target, horizons):
    """Count only paths that switched to the correction target at step zero."""
    old = leader(original)
    if len(old) != 1 or old == (target,) or leader(path[0]) != (target,):
        return None
    returns = [leader(weights) == old for weights in path]
    first = next((i for i, returned in enumerate(returns) if returned), None)
    return {h: (int(returns[h]), int(first is not None and first <= h))
            for h in horizons}


def evaluate(seeds=200, delay=10, settle=6, dose=4, horizons=(12, 48, 96)):
    if (seeds < 1 or delay < 0 or settle < 1 or dose < 1
            or not horizons or any(h < 1 for h in horizons)
            or tuple(sorted(set(horizons))) != tuple(horizons)):
        raise ValueError("need positive, distinct, increasing horizons and valid calibration")
    cfg = setup()
    results = {}
    for mode in MODES:
        prefix = "noise_only" if mode == "no_feedback" else "symmetric"
        switched = 0
        counts = {h: dict(at_end=0, ever=0) for h in horizons}
        for seed in range(seeds):
            target = TECH if seed % 2 == 0 else GREEN
            for order in ("AB", "BA"):
                weights = trial(order, prefix, seed, delay, delay + settle, cfg)
                # Reuse prefixes of one trajectory instead of resampling at each horizon.
                path = challenge(weights, mode, target, dose, seed, horizons[-1], cfg)
                metrics = path_metrics(weights, path, target, horizons)
                if metrics is not None:
                    switched += 1
                    for h, (end, ever) in metrics.items():
                        counts[h]["at_end"] += end
                        counts[h]["ever"] += ever
        results[mode] = dict(immediate_switches=switched, horizons=counts)
    return dict(seeds=seeds, delay=delay, settle=settle, dose=dose, modes=results)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--seeds", type=int, default=200)
    parser.add_argument("--delay", type=int, default=10)
    parser.add_argument("--settle", type=int, default=6)
    parser.add_argument("--dose", type=int, default=4)
    parser.add_argument("--horizons", type=int, nargs="+", default=(12, 48, 96))
    args = parser.parse_args()
    try:
        result = evaluate(**vars(args))
    except ValueError as exc:
        parser.error(str(exc))
    print(json.dumps(result, indent=2))


if __name__ == "__main__":
    main()
