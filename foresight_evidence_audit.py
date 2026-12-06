"""Audit explicitly declared evidence provenance without fetching external data."""
import argparse
import json
from math import exp, fsum, log
from pathlib import Path

from foresight_engine import ForesightEngine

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


def audit(records):
    by_id = validate(records)
    lineage = ancestry(by_id)
    engine = ForesightEngine()
    initial = {f.name: log(f.probability) for f in engine.futures}
    row_log = {
        key: {f.name: log(engine.calculate_resonance(f, row['text']))
              for f in engine.futures}
        for key, row in by_id.items()
    }
    source_ids = sorted(key for key, row in by_id.items() if row['kind'] == 'source')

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
    return {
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


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('input', type=Path, help='JSON array of declared evidence records')
    args = parser.parse_args()
    try:
        records = json.loads(args.input.read_text(encoding='utf-8'))
        result = audit(records)
    except (OSError, ValueError) as exc:
        parser.error(str(exc))
    print(json.dumps(result, indent=2, ensure_ascii=False))


if __name__ == '__main__':
    main()
