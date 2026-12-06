"""Measure verified recovery when replicas share failures, not evidence votes."""

from argparse import ArgumentParser
import json
from random import Random

from experiments.anchor_integrity import ArchiveRecord, read_anchor
from experiments.memory_audit import make_case, review


def recover(case, expected, replicas):
    """Admit the first verified copy once; otherwise retain the early result."""
    for name, replica in replicas:
        result, status = read_anchor(case, expected, replica, verify=True)
        if status == 'accepted':
            return result, name
    result, _ = read_anchor(case, expected, None, verify=True)
    return result, 'unresolved'


def experiment(n, seed, fault_rate):
    cases_rng, faults_rng = Random(seed), Random(seed + 1)
    sharing = {'independent': 0.0, 'half_shared': 0.5, 'fully_shared': 1.0}
    arms = {name: dict(correct=0, backup_faults=0, recovered_by_backup=0,
                      unresolved=0, disagrees_with_raw=0)
            for name in ('primary_only', *sharing)}
    raw_correct = primary_faults = 0

    for key in range(n):
        case = make_case(cases_rng)
        original = ArchiveRecord(key, case.archive_anchor)
        expected = original.fingerprint()
        stale = ArchiveRecord(key, original.anchor + 1)
        primary_draw, backup_draw, share_draw = (faults_rng.random() for _ in range(3))
        primary_fault = primary_draw < fault_rate
        primary_faults += primary_fault
        primary = ('primary', stale if primary_fault else original)
        raw = review(case, 'raw', 'blind', 'unique', 0)
        raw_correct += raw['label'] == case.truth

        for name, counts in arms.items():
            replicas = [primary]
            if name in sharing:
                backup_fault = (primary_draw if share_draw < sharing[name]
                                else backup_draw) < fault_rate
                counts['backup_faults'] += backup_fault
                replicas.append(('backup', stale if backup_fault else original))
            result, source = recover(case, expected, replicas)
            counts['correct'] += result['label'] == case.truth
            counts['recovered_by_backup'] += source == 'backup'
            counts['unresolved'] += source == 'unresolved'
            counts['disagrees_with_raw'] += result['label'] != raw['label']

    for counts in arms.values():
        counts['accuracy'] = counts['correct'] / n
        counts['verified_fraction'] = 1 - counts['unresolved'] / n
    return dict(n=n, seed=seed, fault_rate=fault_rate,
                raw_accuracy=raw_correct / n, primary_faults=primary_faults, arms=arms)


def main():
    parser = ArgumentParser(description=__doc__)
    parser.add_argument('--cases', type=int, default=10_000)
    parser.add_argument('--seed', type=int, default=301)
    parser.add_argument('--fault-rate', type=float, default=.20)
    args = parser.parse_args()
    if args.cases < 1 or not 0 <= args.fault_rate <= 1:
        parser.error('cases must be positive and fault rate must be in [0, 1]')
    print(json.dumps(experiment(args.cases, args.seed, args.fault_rate), indent=2))


if __name__ == '__main__':
    main()
