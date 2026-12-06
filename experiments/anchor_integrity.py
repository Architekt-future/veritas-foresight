"""Paired synthetic test: a reachable archive record need not be the right one."""

from argparse import ArgumentParser
from dataclasses import dataclass, replace
from hashlib import sha256
import json
from random import Random

from experiments.memory_audit import make_case, review


@dataclass(frozen=True)
class ArchiveRecord:
    key: int
    anchor: int

    def fingerprint(self):
        return sha256(f'foresight-anchor-v1:{self.key}:{self.anchor}'.encode('ascii')).hexdigest()


def read_anchor(case, expected, record, *, verify):
    if record is None:
        return review(case, 'linked', 'blind', 'unique', 0,
                      archive_available=False), 'missing'
    if verify and record.fingerprint() != expected:
        # Keep the prior result, but don't interpret the delayed signal using
        # an unverified timestamp.
        return review(case, 'linked', 'blind', 'unique', 0,
                      archive_available=False), 'mismatch'
    return review(replace(case, archive_anchor=record.anchor),
                  'linked', 'blind', 'unique', 0), 'accepted'


def experiment(n, seed, fault_rate):
    cases_rng, faults_rng = Random(seed), Random(seed + 1)
    names = ('raw', 'availability_only', 'content_bound')
    metrics = {name: dict(correct=0, corrections=0, harmful_reversals=0,
                          disagrees_with_raw=0, joined=0, rejected_mismatches=0)
               for name in names}
    faults = 0
    for key in range(n):
        case = make_case(cases_rng)
        original = ArchiveRecord(key, case.archive_anchor)
        expected = original.fingerprint()
        if faults_rng.random() < fault_rate:
            # Simulate a stale or misbound timestamp in a reachable slot.
            stale_anchor = (original.anchor + faults_rng.randrange(1, 999_990_000)
                            - 10_000) % 999_990_000 + 10_000
            record = replace(original, anchor=stale_anchor)
            faults += 1
        else:
            record = original

        raw = review(case, 'raw', 'blind', 'unique', 0)
        rows = (('raw', raw, 'accepted'),
                ('availability_only', *read_anchor(case, expected, record, verify=False)),
                ('content_bound', *read_anchor(case, expected, record, verify=True)))
        for name, result, status in rows:
            counts = metrics[name]
            correct = result['label'] == case.truth
            initial = case.early == case.truth
            counts['correct'] += correct
            counts['corrections'] += correct and not initial
            counts['harmful_reversals'] += initial and not correct
            counts['disagrees_with_raw'] += result['label'] != raw['label']
            counts['joined'] += result['joined']
            counts['rejected_mismatches'] += status == 'mismatch'

    for counts in metrics.values():
        counts['accuracy'] = counts['correct'] / n
    return dict(n=n, seed=seed, fault_rate=fault_rate,
                injected_faults=faults, arms=metrics)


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
