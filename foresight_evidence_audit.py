"""Audit explicitly declared evidence provenance without fetching external data."""
import argparse
import json
from itertools import combinations
from math import exp, fsum, log
from pathlib import Path

from foresight_engine import ForesightEngine

PAIR_AUDIT_MAX_SOURCES = 40
DEPENDENCY_AUDIT_MAX_GROUPS = 100
GROUP_PAIR_AUDIT_MAX_GROUPS = 40
MINIMUM_AUDIT_MAX_SOURCES = 12
REVISION_AUDIT_MAX_CASES = 100
REVISION_PAIR_AUDIT_MAX_CASES = 40

KINDS = {'source', 'reprint', 'interpretation', 'generated', 'unknown'}


def _nonblank(x):
    return isinstance(x, str) and bool(x.strip())


def validate(records):
    """Return records by ID. An origin is an editorial assertion, not a URL."""
    if not isinstance(records, list) or not records:
        raise ValueError('input must be a non-empty JSON array')
    by_id, origins = {}, set()
    for row in records:
        if not isinstance(row, dict):
            raise ValueError('each record must be an object')
        key, kind, text = (row.get(k) for k in ('id', 'kind', 'text'))
        parents = row.get('parents', [])
        origin = row.get('origin')
        if not _nonblank(key) or not isinstance(kind, str) or kind not in KINDS or not _nonblank(text):
            raise ValueError('each record needs a nonblank id and text, and a known kind')
        if key in by_id:
            raise ValueError(f'duplicate record id: {key}')
        if not isinstance(parents, list) or any(not _nonblank(p) for p in parents):
            raise ValueError(f'{key}: parents must be an array of nonblank ids')
        if len(set(parents)) != len(parents):
            raise ValueError(f'{key}: duplicate parent')
        if kind == 'source':
            if parents or not _nonblank(origin):
                raise ValueError(f'{key}: a source needs an origin and cannot have parents')
            origin = origin.strip()
            if origin in origins:
                raise ValueError(f'{key}: duplicate source origin; link the copy to its source instead')
            origins.add(origin)
        elif origin is not None:
            raise ValueError(f'{key}: only source records assert an origin')
        if kind in {'reprint', 'interpretation'} and not parents:
            raise ValueError(f'{key}: missing parent; use unknown if provenance is not established')
        by_id[key] = {'id': key, 'kind': kind, 'text': text, 'parents': parents, 'origin': origin}
    for key, row in by_id.items():
        missing = set(row['parents']) - by_id.keys()
        if missing:
            raise ValueError(f'{key}: unknown parent: {", ".join(sorted(missing))}')
    return by_id


def ancestry(by_id):
    """Resolve ancestry iteratively, so long reprint chains do not overflow."""
    children = {key: [] for key in by_id}
    remaining = {key: len(row['parents']) for key, row in by_id.items()}
    for key, row in by_id.items():
        for parent in row['parents']:
            children[parent].append(key)
    todo = [key for key, n in remaining.items() if not n]
    result = {}
    while todo:
        key = todo.pop()
        row = by_id[key]
        parents = [result[p] for p in row['parents']]
        roots = {key} if row['kind'] == 'source' else set().union(*(p[0] for p in parents))
        unresolved = (row['kind'] == 'unknown'
                      or (not parents and row['kind'] != 'source')
                      or any(p[1] for p in parents))
        result[key] = roots, unresolved
        for child in children[key]:
            remaining[child] -= 1
            if remaining[child] == 0:
                todo.append(child)
    if len(result) != len(by_id):
        raise ValueError('provenance graph contains a cycle')
    return result


def normalized(log_weights):
    highest = max(log_weights.values())
    raw = {name: exp(value-highest) for name, value in log_weights.items()}
    total = fsum(raw.values())
    return {name: value/total for name, value in raw.items()}


def leaders(weights):
    top = max(weights.values())
    return [n for n, value in weights.items() if abs(value - top) <= 1e-12]


def validate_dependency_groups(groups, source_ids):
    """Groups are declared shared dependencies, not inferred common origins."""
    if not isinstance(groups, list) or len(groups) > DEPENDENCY_AUDIT_MAX_GROUPS:
        raise ValueError(f'dependency groups must be an array of at most {DEPENDENCY_AUDIT_MAX_GROUPS} groups')
    known = set(source_ids)
    by_id = {}
    for group in groups:
        if not isinstance(group, dict) or not _nonblank(group.get('id')):
            raise ValueError('each dependency group needs a nonblank id')
        key = group['id'].strip()
        members = group.get('source_ids')
        if key in by_id:
            raise ValueError(f'duplicate dependency group: {key}')
        if not isinstance(members, list) or not members or any(not _nonblank(x) for x in members):
            raise ValueError(f'{key}: source_ids must be a non-empty array of source ids')
        if len(set(members)) != len(members):
            raise ValueError(f'{key}: duplicate source id')
        invalid = set(members) - known
        if invalid:
            raise ValueError(f'{key}: not a declared source: {", ".join(sorted(invalid))}')
        by_id[key] = sorted(members)
    return by_id


def validate_source_revisions(revisions, by_id):
    """Independent, explicitly declared replacement scenarios; never new evidence."""
    if not isinstance(revisions, list) or len(revisions) > REVISION_AUDIT_MAX_CASES:
        raise ValueError(f'source revisions must be an array of at most {REVISION_AUDIT_MAX_CASES} cases')
    cases = {}
    for case in revisions:
        if not isinstance(case, dict) or not _nonblank(case.get('id')):
            raise ValueError('each source revision needs a nonblank id')
        key = case['id'].strip()
        source = case.get('source_id')
        if key in cases:
            raise ValueError(f'{key}: duplicate source revision id')
        if not _nonblank(source) or source not in by_id or by_id[source]['kind'] != 'source':
            raise ValueError(f'{key}: source_id must identify a declared source')
        before, after = case.get('expected_text'), case.get('replacement_text')
        if not _nonblank(before) or not _nonblank(after):
            raise ValueError(f'{key}: expected_text and replacement_text must be nonblank strings')
        if before != by_id[source]['text']:
            raise ValueError(f'{key}: expected_text does not match the baseline source')
        cases[key] = (source, after)
    return cases


def audit(records, *, pair_sensitivity=False, dependency_groups=None,
          group_pair_sensitivity=False, minimum_removals=False, source_revisions=None,
          revision_pair_sensitivity=False):
    by_id = validate(records)
    lineage = ancestry(by_id)
    source_ids = sorted(key for key, row in by_id.items() if row['kind'] == 'source')
    if pair_sensitivity and len(source_ids) > PAIR_AUDIT_MAX_SOURCES:
        raise ValueError(f'pair audit supports at most {PAIR_AUDIT_MAX_SOURCES} declared sources')
    if minimum_removals and len(source_ids) > MINIMUM_AUDIT_MAX_SOURCES:
        raise ValueError(f'minimum-removal audit supports at most {MINIMUM_AUDIT_MAX_SOURCES} declared sources')
    groups = (None if dependency_groups is None
              else validate_dependency_groups(dependency_groups, source_ids))
    if group_pair_sensitivity:
        if groups is None:
            raise ValueError('group pair audit requires declared dependency groups')
        if len(groups) > GROUP_PAIR_AUDIT_MAX_GROUPS:
            raise ValueError(f'group pair audit supports at most {GROUP_PAIR_AUDIT_MAX_GROUPS} groups')
    revisions = (None if source_revisions is None
                 else validate_source_revisions(source_revisions, by_id))
    if revision_pair_sensitivity:
        if revisions is None:
            raise ValueError('revision pair audit requires declared source revisions')
        if len(revisions) > REVISION_PAIR_AUDIT_MAX_CASES:
            raise ValueError(f'revision pair audit supports at most {REVISION_PAIR_AUDIT_MAX_CASES} cases')
    engine = ForesightEngine()
    initial = {f.name: log(f.probability) for f in engine.futures}
    row_log = {
        key: {f.name: log(engine.calculate_resonance(f, row['text']))
              for f in engine.futures}
        for key, row in by_id.items()
    }

    def total(keys):
        return {name: fsum([base, *(row_log[k][name] for k in keys)])
                for name, base in initial.items()}

    combined = total(source_ids)
    eligible = normalized(combined)
    naive = normalized(total(sorted(by_id)))
    first = leaders(eligible)
    leave_out = []
    for key in source_ids:
        reduced = normalized({name: combined[name] - row_log[key][name] for name in combined})
        new = leaders(reduced)
        leave_out.append({
            'removed_source': key, 'weights': reduced, 'leaders': new, 'leader_changed': first != new,
            'weight_redistributed_pp': 50 * fsum(abs(eligible[n] - reduced[n]) for n in eligible)
        })
    reasons = {
        'source': 'declared_unique_origin', 'reprint': 'derived_not_independent',
        'interpretation': 'interpretation_not_evidence', 'generated': 'system_text_not_evidence',
        'unknown': 'origin_unresolved',
    }
    result = {
        'method': 'declared-provenance-v1', 'eligible_sources': len(source_ids),
        'records': [{**row, 'source_ancestors': sorted(lineage[key][0]),
                     'has_unresolved_ancestry': lineage[key][1],
                     'counted': row['kind'] == 'source', 'reason': reasons[row['kind']],
                     'heuristic_multipliers': {name: exp(v) for name, v in row_log[key].items()}}
                    for key, row in by_id.items()],
        'weights': {'source_only': eligible, 'each_record_naive': naive},
        'leaders': {'source_only': first, 'each_record_naive': leaders(naive)},
        'leave_one_source_out': sorted(leave_out, key=lambda a: (-a['weight_redistributed_pp'],
                                                              a['removed_source'])),
    }

    if pair_sensitivity:
        changes_alone = {row['removed_source']: row['leader_changed'] for row in leave_out}
        pairs = []
        for left, right in combinations(source_ids, 2):
            weights = normalized({
                name: fsum((combined[name], -row_log[left][name], -row_log[right][name]))
                for name in combined
            })
            current = leaders(weights)
            changed = current != first
            pairs.append({
                'removed_sources': [left, right], 'weights': weights, 'leaders': current,
                'leader_changed': changed,
                'missed_by_single_removals': changed and not (changes_alone[left] or changes_alone[right]),
            })
        result['leave_two_sources_out'] = pairs

    if minimum_removals:
        # Enumerate in increasing cardinality. Complete the first changing
        # layer rather than choosing an arbitrary first witness. Empty
        # evidence is reported separately; it is not a rival conclusion.
        counts, examples = [], []
        source_set = set(source_ids)
        for size in range(1, len(source_ids)):
            checked = 0
            for removed in combinations(source_ids, size):
                checked += 1
                remaining = sorted(source_set.difference(removed))
                weights = normalized(total(remaining))
                current = leaders(weights)
                if current != first:
                    examples.append({
                        'removed_sources': list(removed), 'remaining_sources': remaining,
                        'weights': weights, 'leaders': current,
                        'original_leaders_retained': sorted(set(first).intersection(current)),
                    })
            counts.append({'removed_count': size, 'tested': checked, 'changed': len(examples)})
            if examples:
                break
        prior_weights = normalized(initial)
        result['minimum_removal_sensitivity'] = {
            'status': ('NO_ELIGIBLE_SOURCES' if not source_ids else
                       'FOUND' if examples else 'NO_CHANGE_WITH_EVIDENCE_REMAINING'),
            'minimum_removed_count': counts[-1]['removed_count'] if examples else None,
            'tested_layers': counts, 'minimal_examples': examples,
            'prior_only': {'removed_sources': source_ids, 'weights': prior_weights,
                           'leaders': leaders(prior_weights),
                           'leader_changed': first != leaders(prior_weights)},
        }

    if revisions is not None:
        # Recompute from the same prior and all original source IDs, substituting
        # exactly one source text. Scenarios are not cumulative and descendants
        # are not reclassified or counted as new origins.
        cases = []
        for key, (source, replacement) in sorted(revisions.items()):
            updated_log = {f.name: log(engine.calculate_resonance(f, replacement))
                           for f in engine.futures}
            revised_weights = normalized({
                name: fsum([base, *(updated_log[name] if k == source else row_log[k][name]
                                    for k in source_ids)])
                for name, base in initial.items()
            })
            current = leaders(revised_weights)
            # Compare to actual fresh recomputation with the source absent,
            # including the no-evidence case, not an asserted rival outcome.
            remaining = [k for k in source_ids if k != source]
            removed_weights = normalized(total(remaining))
            removed_leaders = leaders(removed_weights)
            changed = current != first
            cases.append({
                'revision_id': key, 'source_id': source, 'origin': by_id[source]['origin'],
                'expected_text': by_id[source]['text'], 'replacement_text': replacement,
                'source_count': len(source_ids), 'weights': revised_weights,
                'leaders': current, 'leader_changed': changed,
                'original_leaders_retained': sorted(set(first).intersection(current)),
                'weight_redistributed_pp': 50 * fsum(abs(eligible[n] - revised_weights[n])
                                                     for n in eligible),
                'removal_comparator': {'prior_only': not remaining, 'weights': removed_weights,
                                       'leaders': removed_leaders,
                                       'leader_changed': removed_leaders != first},
                'missed_by_single_removal': (changed and bool(remaining)
                                             and removed_leaders == first),
            })
        result['source_revision_sensitivity'] = cases
        if revision_pair_sensitivity:
            # Distinct-source scenarios compose against one frozen baseline.
            # Two alternatives targeting the same record are incompatible,
            # even if their replacement text is identical.
            by_revision = {case['revision_id']: case for case in cases}
            pair_cases, incompatible = [], []
            revision_logs = {
                key: {f.name: log(engine.calculate_resonance(f, replacement))
                      for f in engine.futures}
                for key, (_, replacement) in revisions.items()
            }
            for a, b in combinations(sorted(revisions), 2):
                left, right = revisions[a][0], revisions[b][0]
                if left == right:
                    incompatible.append({'revision_ids': [a, b], 'source_id': left})
                    continue
                replacement_logs = {left: revision_logs[a], right: revision_logs[b]}
                weights = normalized({
                    name: fsum([base, *(replacement_logs.get(k, row_log[k])[name]
                                        for k in source_ids)])
                    for name, base in initial.items()
                })
                current = leaders(weights)
                changed = current != first
                remaining = [k for k in source_ids if k not in replacement_logs]
                removed_weights = normalized(total(remaining))
                removed_leaders = leaders(removed_weights)
                pair_cases.append({
                    'revision_ids': [a, b], 'source_ids': sorted([left, right]),
                    'source_count': len(source_ids), 'weights': weights,
                    'leaders': current, 'leader_changed': changed,
                    'original_leaders_retained': sorted(set(first).intersection(current)),
                    'weight_redistributed_pp': 50 * fsum(abs(eligible[n] - weights[n])
                                                         for n in eligible),
                    'missed_by_single_revisions': changed and not (
                        by_revision[a]['leader_changed'] or by_revision[b]['leader_changed']),
                    'removal_comparator': {
                        'prior_only': not remaining, 'weights': removed_weights,
                        'leaders': removed_leaders, 'leader_changed': removed_leaders != first,
                    },
                    'missed_by_pair_removal': (changed and bool(remaining)
                                               and removed_leaders == first),
                })
            result['source_revision_pair_sensitivity'] = {
                'pairs': pair_cases, 'incompatible_same_source': incompatible,
            }

    if groups is not None:
        covered = set().union(*(set(ids) for ids in groups.values()))
        results = []
        for key, ids in sorted(groups.items()):
            remaining = sorted(set(source_ids) - set(ids))
            weights = normalized(total(remaining))
            current = leaders(weights)
            results.append({
                'group_id': key, 'removed_sources': ids,
                'remaining_source_count': len(remaining), 'prior_only': not remaining,
                'weights': weights, 'leaders': current, 'leader_changed': current != first,
                'weight_redistributed_pp': 50 * fsum(abs(eligible[n] - weights[n]) for n in eligible)
            })
        result['dependency_group_sensitivity'] = {
            'groups': results,
            'not_covered_source_ids': sorted(set(source_ids) - covered),
        }
        if group_pair_sensitivity:
            changed_alone = {row['group_id']: row['leader_changed'] for row in results}
            group_sets = {key: set(ids) for key, ids in groups.items()}
            pair_results = []
            for left, right in combinations(sorted(groups), 2):
                union = group_sets[left] | group_sets[right]
                remaining = sorted(set(source_ids) - union)
                weights = normalized(total(remaining))
                current = leaders(weights)
                changed = current != first
                pair_results.append({
                    'group_ids': [left, right], 'removed_sources': sorted(union),
                    'shared_sources': sorted(group_sets[left] & group_sets[right]),
                    'remaining_source_count': len(remaining), 'prior_only': not remaining,
                    'weights': weights, 'leaders': current, 'leader_changed': changed,
                    'missed_by_single_group_removals': changed and not (
                        changed_alone[left] or changed_alone[right]),
                    'weight_redistributed_pp': 50 * fsum(abs(eligible[n] - weights[n]) for n in eligible),
                })
            result['dependency_group_pair_sensitivity'] = pair_results
    return result


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('input', type=Path, help='JSON array of declared evidence records')
    parser.add_argument('--pairs', action='store_true',
                        help='also audit every pair of declared source removals (max 40 sources)')
    parser.add_argument('--groups', type=Path,
                        help='JSON array of declared dependency groups; remove each group separately')
    parser.add_argument('--group-pairs', action='store_true',
                        help='audit each pair of declared groups as one union (requires --groups, max 40 groups)')
    parser.add_argument('--minimum-removals', action='store_true',
                        help='find smallest removal sets changing leaders while evidence remains (max 12 sources)')
    parser.add_argument('--revisions', type=Path,
                        help='JSON array of counterfactual single-source text replacements (max 100 cases)')
    parser.add_argument('--revision-pairs', action='store_true',
                        help='audit pairs of distinct-source revisions (requires --revisions, max 40 cases)')
    args = parser.parse_args()
    try:
        records = json.loads(args.input.read_text(encoding='utf-8'))
        groups = json.loads(args.groups.read_text(encoding='utf-8')) if args.groups else None
        if args.groups and groups is None:
            raise ValueError('dependency groups must be a JSON array, not null')
        revisions = json.loads(args.revisions.read_text(encoding='utf-8')) if args.revisions else None
        if args.revisions and revisions is None:
            raise ValueError('source revisions must be a JSON array, not null')
        result = audit(records, pair_sensitivity=args.pairs, dependency_groups=groups,
                       group_pair_sensitivity=args.group_pairs, minimum_removals=args.minimum_removals,
                       source_revisions=revisions, revision_pair_sensitivity=args.revision_pairs)
    except (OSError, ValueError) as exc:
        parser.error(str(exc))
    print(json.dumps(result, indent=2, ensure_ascii=False))


if __name__ == '__main__':
    main()
