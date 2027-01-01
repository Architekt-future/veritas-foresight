"""Append-only forecast revisions, separate from the v0.1 frozen cohort.

Evidence assessments must be supplied explicitly; this module does not infer
likelihood ratios from text. The externally pinned base and chain head are
required. Trusted time, source status and actual outcome remain external.
"""
import argparse
import copy
import math
from datetime import datetime, timezone

from foresight_forecast import (
    verify, build_question, digest, text_digest, obj_fields, nonblank,
    bounded_list, utc, stamp, load, save_new, score, MAX_RECORDS, MAX_QUESTIONS,
)

SCHEMA = 'foresight-revision-v0.1'
MAX_REVISIONS = 128


def initial(packet, expected_base):
    p = verify(packet, expected_base)
    state = {}
    for q, f in zip(p['spec']['questions'], p['forecasts'], strict=True):
        state[q['id']] = {
            'spec': copy.deepcopy(q), 'forecast': copy.deepcopy(f),
            'issued_at': p['issued_at'],
            'seen_ids': set(r['id'] for r in q['evidence']),
            'versions': [{'issued_at': p['issued_at'], 'sha256': expected_base,
                          'probability': f['forecast_probability']}],
        }
    return p, state


def apply_patch(current, patch, issued_at, previous_time):
    obj_fields(patch, ('question_id', 'reason', 'outcome_status', 'new_evidence',
                       'source_revisions', 'groups'))
    if patch['outcome_status'] != 'UNRESOLVED':
        raise ValueError('revisions require a declared unresolved outcome')
    nonblank(patch['reason'], 'revision reason')
    t = utc(issued_at)
    if t <= utc(previous_time) or t >= utc(current['spec']['deadline']):
        raise ValueError('revision time must be after the prior checkpoint and before deadline')
    question_time = utc(current['issued_at'])
    q = copy.deepcopy(current['spec'])
    old_records = {r['id']: r for r in q['evidence']}
    added = bounded_list(patch['new_evidence'], MAX_RECORDS, 'new evidence')
    replacements = bounded_list(patch['source_revisions'], MAX_RECORDS, 'source revisions')
    if not added and not replacements:
        raise ValueError('nothing newly known: retain the existing forecast')
    old_ids = current['seen_ids']
    new_ids, changed_roots = set(), set()
    for r in added:
        if not isinstance(r, dict):
            raise ValueError('new record must be object')
        k = nonblank(r.get('id'), 'new evidence id')
        if k in old_ids or k in new_ids:
            raise ValueError('historical evidence IDs cannot be recycled')
        if not question_time < utc(r.get('known_at')) <= t:
            raise ValueError('new evidence must have been learned since the last checkpoint')
        new_ids.add(k)
        if r.get('kind') == 'source':
            changed_roots.add(k)

    replacement_map = {}
    for r in replacements:
        obj_fields(r, ('source_id', 'expected_text_sha256', 'replacement'))
        k = nonblank(r['source_id'], 'source id')
        old = old_records.get(k)
        new = r['replacement']
        if k in replacement_map or old is None or old['kind'] != 'source':
            raise ValueError('replacement must identify one existing source root')
        if not isinstance(new, dict) or new.get('id') != k or new.get('kind') != 'source' or new.get('origin') != old['origin']:
            raise ValueError('replacement must retain source ID, kind and origin')
        if r['expected_text_sha256'] != text_digest(old['text']):
            raise ValueError('source version mismatch')
        if new.get('text') == old['text']:
            raise ValueError('unchanged text is not a new source revision')
        if not question_time < utc(new.get('known_at')) <= t:
            raise ValueError('source replacement must be newly learned')
        replacement_map[k] = copy.deepcopy(new)
        changed_roots.add(k)

    # Old derived records refer to the prior source version. Keep them in
    # historical checkpoints, not the current evidence projection. Never
    # reassign them to revised source text or recycle their IDs.
    stale = set()
    changed = set(replacement_map)
    while True:
        next_stale = {k for k, r in old_records.items()
                      if k not in changed and k not in stale
                      and set(r.get('parents', [])).intersection(changed | stale)}
        if not next_stale:
            break
        stale |= next_stale
    q['evidence'] = [replacement_map.get(r['id'], r) for r in q['evidence']
                     if r['id'] not in stale] + copy.deepcopy(added)
    old_groups = {g['id']: g for g in q['groups']}
    groups = patch['groups']
    if not isinstance(groups, list):
        raise ValueError('groups must be a complete array')
    new_groups = {}
    for g in groups:
        if not isinstance(g, dict):
            raise ValueError('group must be object')
        k = nonblank(g.get('id'), 'group id')
        if k in new_groups:
            raise ValueError('duplicate group ID')
        new_groups[k] = g
    if not old_groups.keys() <= new_groups.keys():
        raise ValueError('cannot drop historical groups; neutralize with material evidence')
    for k, g in new_groups.items():
        ids = g.get('source_ids')
        if not isinstance(ids, list) or any(not isinstance(i, str) for i in ids):
            raise ValueError('group source_ids must be an array')
        old = old_groups.get(k)
        if old is not None and not set(old['source_ids']) <= set(ids):
            raise ValueError('cannot remove or reassign a historical source')
        if old != g and not set(ids).intersection(changed_roots):
            raise ValueError('changed likelihood group requires material newly known source evidence')
    q['groups'] = copy.deepcopy(groups)
    computed = build_question(q, t)
    return q, computed, sorted(stale), old_ids | new_ids


def replay(packet, expected_base, chain, expected_head):
    p, state = initial(packet, expected_base)
    events = bounded_list(chain, MAX_REVISIONS, 'revision chain')
    prev, prev_time = expected_base, p['issued_at']
    for event in events:
        obj_fields(event, ('payload', 'sha256'))
        body = event['payload']
        obj_fields(body, ('schema', 'base_sha256', 'parent_sha256', 'issued_at',
                          'patch', 'previous_probability', 'forecast', 'retired_derived_ids'))
        if event['sha256'] != digest(body) or body['base_sha256'] != expected_base or body['parent_sha256'] != prev or body['schema'] != SCHEMA:
            raise ValueError('broken revision chain or base binding')
        k = body['patch'].get('question_id')
        if k not in state:
            raise ValueError('revision cannot create a new question')
        old = state[k]
        q, forecast, stale, ids = apply_patch(old, body['patch'], body['issued_at'], prev_time)
        if (body['previous_probability'] != old['forecast']['forecast_probability']
                or body['forecast'] != forecast or body['retired_derived_ids'] != stale):
            raise ValueError('revision computation mismatch')
        prev = event['sha256']
        prev_time = body['issued_at']
        state[k] = {'spec': q, 'forecast': forecast, 'issued_at': prev_time, 'seen_ids': ids,
                    'versions': old['versions'] + [{'issued_at': prev_time, 'sha256': prev,
                                                    'probability': forecast['forecast_probability']}]}
    if prev != expected_head:
        raise ValueError('chain head differs from independent expected head')
    return p, state, prev_time


def revise(packet, expected_base, chain, expected_head, patch, issued_at):
    _, state, prev_time = replay(packet, expected_base, chain, expected_head)
    if len(chain) >= MAX_REVISIONS:
        raise ValueError('bounded pilot revision count exhausted')
    k = patch.get('question_id')
    if k not in state:
        raise ValueError('revision question not in frozen cohort')
    current = state[k]
    _, forecast, stale, _ = apply_patch(current, patch, issued_at, prev_time)
    body = {'schema': SCHEMA, 'base_sha256': expected_base, 'parent_sha256': expected_head,
            'issued_at': stamp(issued_at), 'patch': copy.deepcopy(patch),
            'previous_probability': current['forecast']['forecast_probability'],
            'forecast': forecast, 'retired_derived_ids': stale}
    return copy.deepcopy(chain) + [{'payload': body, 'sha256': digest(body)}]


def score_revisions(packet, expected_base, chain, expected_head, resolutions, evaluated_at):
    p, states, latest = replay(packet, expected_base, chain, expected_head)
    at = utc(evaluated_at)
    if utc(latest) > at:
        raise ValueError('evaluation cannot include future revisions')
    cutoffs, frozen_resolutions = {}, []
    # Keep the original scorer unchanged. The additional timestamp represents
    # earliest known conclusive outcome evidence, not the later adjudication.
    for r in bounded_list(resolutions, MAX_QUESTIONS, 'resolution records'):
        obj_fields(r, ('id', 'outcome', 'known_at', 'reference', 'basis', 'first_conclusive_at'))
        cutoff = r['first_conclusive_at']
        if cutoff is not None:
            ct = utc(cutoff)
            if ct > utc(r['known_at']) or ct < utc(p['issued_at']):
                raise ValueError('conclusive evidence timestamp outside observation window')
        if r['outcome'] not in {'YES', 'NO'} and cutoff is not None:
            raise ValueError('nonconclusive outcome cannot assert conclusive time')
        cutoffs[r['id']] = cutoff
        frozen_resolutions.append({k: v for k, v in r.items() if k != 'first_conclusive_at'})
    initial_report = score(packet, expected_base, frozen_resolutions, evaluated_at)
    paired = []
    rows = []
    for row in initial_report['rows']:
        versions = states[row['id']]['versions']
        # Nonconclusive / missing outcomes remain in the denominator, not as NO.
        out = {'id': row['id'], 'status': row['status'], 'version_count': len(versions),
               'first_probability': versions[0]['probability'],
               'latest_recorded_probability': versions[-1]['probability']}
        if row['status'] in {'YES', 'NO'}:
            cutoff = cutoffs.get(row['id'])
            if cutoff is None and len(versions) > 1:
                out.update({'comparison_status': 'UNKNOWN_CUTOFF', 'excluded_revisions': len(versions)-1})
            else:
                eligible = [v for i, v in enumerate(versions) if i == 0 or utc(v['issued_at']) < utc(cutoff)]
                # If the outcome was already conclusive at initial issue, the
                # entire event is contaminated for the paired comparison.
                if cutoff is not None and utc(cutoff) <= utc(versions[0]['issued_at']):
                    out.update({'comparison_status': 'OUTCOME_ALREADY_KNOWN_AT_ISSUE',
                                'excluded_revisions': len(versions)-1})
                else:
                    y = row['observed']
                    first, last = eligible[0], eligible[-1]
                    a, b = (first['probability'] - y)**2, (last['probability'] - y)**2
                    out.update({'comparison_status': 'PAIRED', 'first_brier': a, 'last_brier': b,
                                'last_eligible_probability': last['probability'],
                                'last_eligible_sha256': last['sha256'],
                                'last_eligible_issued_at': last['issued_at'],
                                'first_conclusive_at': cutoff,
                                'excluded_revisions': len(versions)-len(eligible),
                                'brier_improvement': a-b})
                    paired.append(out)
        else:
            out['comparison_status'] = 'UNRESOLVED'
        rows.append(out)
    changed = [r for r in paired if r['last_eligible_sha256'] != expected_base]
    def mean(rs, key):
        return math.fsum(r[key] for r in rs) / len(rs) if rs else None
    return {'schema': SCHEMA, 'base_sha256': expected_base, 'chain_head_sha256': expected_head,
            'resolution_sha256': digest(resolutions), 'evaluated_at': stamp(at),
            'original_report': initial_report, 'rows': rows,
            'paired_events': len(paired), 'paired_revised_events': len(changed),
            'paired_first_brier': mean(paired, 'first_brier'), 'paired_last_brier': mean(paired, 'last_brier'),
            'paired_brier_improvement': mean(paired, 'brier_improvement'),
            'revised_only_brier_improvement': mean(changed, 'brier_improvement'),
            'warning': 'First vs last eligible on the same events, not independent samples. Outcome cutoff and source independence are externally asserted; no evidence of calibrated forecasting.'}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    subs = parser.add_subparsers(dest='command', required=True)
    for name in ('revise', 'score'):
        cmd = subs.add_parser(name)
        cmd.add_argument('snapshot')
        cmd.add_argument('input', help='patch for revise; timestamped resolutions for score')
        cmd.add_argument('output')
        cmd.add_argument('--chain', help='existing chain JSON; absent only for initial head')
        cmd.add_argument('--expect-base', required=True)
        cmd.add_argument('--expect-head', required=True)
        cmd.add_argument('--as-of', help='synthetic/retrospective time only; prospective uses current UTC')
    args = parser.parse_args()
    try:
        packet = load(args.snapshot)
        p = verify(packet, args.expect_base)
        if (p['spec']['mode'] == 'prospective') == bool(args.as_of):
            raise ValueError('prospective uses current UTC; synthetic/retrospective require --as-of')
        at = args.as_of or stamp(datetime.now(timezone.utc))
        chain = load(args.chain) if args.chain else []
        if args.command == 'revise':
            result = revise(packet, args.expect_base, chain, args.expect_head, load(args.input), at)
            save_new(args.output, result)
            print(result[-1]['sha256'])
        else:
            report = score_revisions(packet, args.expect_base, chain, args.expect_head, load(args.input), at)
            save_new(args.output, report)
            print(digest(report))
    except (ValueError, KeyError, TypeError, OSError, ArithmeticError, AttributeError) as exc:
        parser.exit(2, f'revision: {exc}\n')


if __name__ == '__main__':
    main()
