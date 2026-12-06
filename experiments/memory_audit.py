"""Synthetic diagnosis: separate compaction losses from prior-dependent review."""
from argparse import ArgumentParser
from dataclasses import dataclass
from itertools import product
import json
from math import exp, log
from random import Random

EARLY_ACCURACY = .67
LATE_ACCURACY = .89
COUNTER_PASS = .35
MEMORIES = ('raw', 'summary', 'linked')
ROUTING = ('blind', 'label_visible')
REPLAYS = ('unique', 'recount_summary')


@dataclass(frozen=True)
class Case:
    truth: int
    early: int
    archive_anchor: int
    delayed_time: int
    gate_draw: float


def make_case(rng):
    truth = 1 if rng.random() < .5 else -1
    early = truth if rng.random() < EARLY_ACCURACY else -truth
    late = truth if rng.random() < LATE_ACCURACY else -truth
    anchor = rng.randrange(10_000, 1_000_000_000)
    return Case(truth, early, anchor, anchor + late * rng.randrange(1, 9), rng.random())


def log_lr(accuracy):
    return log(accuracy / (1 - accuracy))


def review(case, memory, routing, replay, rounds, *, archive_available=True):
    # The compacted arms both keep two fields: an early label and either a
    # generic note or a pointer. The raw arm keeps the anchor directly.
    reference = {
        'raw': case.archive_anchor,
        'summary': None,
        'linked': case.archive_anchor if archive_available else None,
    }[memory]
    late = None if reference is None else (1 if case.delayed_time > reference else -1)
    if late is None:
        disposition = 'missing_anchor'
    elif routing == 'label_visible' and late != case.early and case.gate_draw >= COUNTER_PASS:
        disposition = 'rejected_conflict'
    else:
        disposition = 'admitted'

    # The initial classifier represents one source, regardless of how often
    # the same claim reappears. The replay arm deliberately violates this rule.
    early_votes = 1 if replay == 'unique' else 1 + rounds
    before_late = case.early * early_votes * log_lr(EARLY_ACCURACY)
    score = before_late + (late * log_lr(LATE_ACCURACY) if disposition == 'admitted' else 0)
    return {
        'label': 1 if score > 0 else -1,
        'p_positive': 1 / (1 + exp(-score)) if score >= 0 else exp(score)/(1+exp(score)),
        'joined': late is not None, 'disposition': disposition,
        'early_independent_sources': 1,
        'early_counted_votes': early_votes,
        'admitted_independent_sources': 1 + (disposition == 'admitted'),
    }


def summarize(cases, memory, routing, replay, rounds):
    total = wrong_early = joins = rejects = correct = fixes = harms = 0
    sum_conf = brier = 0.0
    for case in cases:
        row = review(case, memory, routing, replay, rounds)
        initial_correct = case.truth == case.early
        final_correct = case.truth == row['label']
        total += 1
        joins += row['joined']
        rejects += row['disposition'] == 'rejected_conflict'
        wrong_early += not initial_correct
        correct += final_correct
        fixes += not initial_correct and final_correct
        harms += initial_correct and not final_correct
        p = row['p_positive']
        sum_conf += max(p, 1-p)
        brier += (p - (case.truth == 1))**2
    return {
        'accuracy': correct / total, 'corrections': fixes, 'initially_wrong': wrong_early,
        'harmful_reversals': harms, 'initially_right': total-wrong_early,
        'join_rate': joins/total, 'rejected_conflicts': rejects,
        'mean_confidence': sum_conf/total, 'brier_loss': brier/total,
    }


def experiment(n, seed, rounds):
    rng = Random(seed)
    cases = [make_case(rng) for _ in range(n)]
    return {
        'n': n, 'seed': seed, 'rounds': rounds,
        'generator': {'early_accuracy': EARLY_ACCURACY, 'late_accuracy': LATE_ACCURACY,
                      'conflict_admission_when_label_visible': COUNTER_PASS},
        'arms': [{
            'memory': m, 'routing': g, 'replay': r,
            **summarize(cases, m, g, r, rounds),
        } for m, g, r in product(MEMORIES, ROUTING, REPLAYS)],
    }


def main():
    parser = ArgumentParser(description=__doc__)
    parser.add_argument('--cases', type=int, default=10_000)
    parser.add_argument('--seed', type=int, default=301)
    parser.add_argument('--rounds', type=int, default=3)
    args = parser.parse_args()
    if args.cases < 1 or args.rounds < 0:
        parser.error('cases must be positive and rounds nonnegative')
    print(json.dumps(experiment(args.cases, args.seed, args.rounds), indent=2))


if __name__ == '__main__':
    main()
