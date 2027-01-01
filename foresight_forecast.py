"""Experimental, offline binary forecast contracts; never a production decision gate.

Resonance is diagnostic only. Numerical odds come from declared, reviewed
assumptions, not from Veritas scores, RSS volume, or simulated outcomes.
"""
import argparse
import hashlib
import json
import math
from datetime import datetime, timezone
from pathlib import Path

from foresight_evidence_audit import audit, validate, ancestry

SCHEMA = 'foresight-forecast-v0.1'
MODES = {'synthetic', 'retrospective', 'prospective'}
MAX_QUESTIONS = 128
MAX_RECORDS = 100
MAX_GROUPS = 40


def canonical(obj):
    return json.dumps(obj, ensure_ascii=False, sort_keys=True,
                      separators=(',', ':'), allow_nan=False).encode('utf-8')


def digest(obj):
    return hashlib.sha256(canonical(obj)).hexdigest()


def text_digest(text):
    return hashlib.sha256(text.encode('utf-8')).hexdigest()


def obj_fields(obj, required, optional=()):
    if not isinstance(obj, dict):
        raise ValueError('expected object')
    if set(required) - obj.keys() or obj.keys() - set(required) - set(optional):
        raise ValueError(f'wrong fields: expected {sorted(required)}; optional {sorted(optional)}')


def nonblank(value, name):
    if not isinstance(value, str) or not value.strip() or len(value) > 20000:
        raise ValueError(f'{name}: nonblank text required')
    return value


def utc(value):
    """Require seconds or finer and a real UTC offset; normalize for comparisons."""
    if not isinstance(value, str) or 'T' not in value:
        raise ValueError('timestamp must be ISO 8601 with timezone')
    try:
        dt = datetime.fromisoformat(value.replace('Z', '+00:00'))
    except ValueError as exc:
        raise ValueError('invalid timestamp') from exc
    if dt.tzinfo is None or dt.utcoffset() is None:
        raise ValueError('timestamp must include timezone')
    return dt.astimezone(timezone.utc)


def stamp(dt):
    return utc(dt).isoformat().replace('+00:00', 'Z') if isinstance(dt, str) else dt.astimezone(timezone.utc).isoformat().replace('+00:00', 'Z')


def finite_number(value, name, minimum, maximum):
    if isinstance(value, bool) or not isinstance(value, (int, float)):
        raise ValueError(f'{name}: numeric value required')
    if not math.isfinite(value) or not minimum <= value <= maximum:
        raise ValueError(f'{name}: outside allowed range')
    return float(value)


def bounded_list(value, maxlen, name):
    if not isinstance(value, list) or len(value) > maxlen:
        raise ValueError(f'{name}: expected at most {maxlen} items')
    return value


def veritas_observation(response, text, version):
    """Adapt an existing full-text Veritas response; no live call or truth label.

    The caller supplies the version from the observed deployment/health receipt.
    The digest binds the response and exact local input, not its truth.
    """
    nonblank(version, 'Veritas version')
    if not isinstance(response, dict) or response.get('article_text') != text:
        raise ValueError('Veritas response input mismatch')
    scope = response.get('analysis_scope', {})
    if scope.get('truncated') is not False or scope.get('analyzed_words') != scope.get('input_words'):
        raise ValueError('Veritas did not cover the full input')
    if not isinstance(scope.get('input_words'), int) or isinstance(scope['input_words'], bool) or scope['input_words'] < 1:
        raise ValueError('missing full-text scope')
    context = finite_number(response.get('context_completeness', {}).get('score'),
                            'context_score', 0, 1)
    entropy = finite_number(response.get('entropy'), 'entropy', 0, 1)
    count = response.get('triggered_count')
    if isinstance(count, bool) or not isinstance(count, int) or count < 0:
        raise ValueError('missing diagnostic module count')
    status = 'advisory' if (context > 0 or count or response.get('auto_witness_triggered')
                            or response.get('advisory_signals') or response.get('ard_is_flagged')) else 'ok'
    return {'version': version, 'status': status, 'input_sha256': text_digest(text),
            'response_sha256': digest(response), 'context_score': context, 'entropy': entropy}


def build_question(q, issued):
    obj_fields(q, ('id', 'question', 'yes_rule', 'no_rule', 'deadline',
                   'resolution_source', 'prior', 'evidence', 'groups'),
               ('prior_basis',))
    for k in ('id', 'question', 'yes_rule', 'no_rule', 'resolution_source'):
        nonblank(q[k], k)
    if q['yes_rule'].strip() == q['no_rule'].strip():
        raise ValueError('yes and no rules must differ')
    if utc(q['deadline']) <= issued:
        raise ValueError('forecast deadline must follow issue time')
    prior = finite_number(q['prior'], 'prior', .01, .99)
    if prior != .5:
        nonblank(q.get('prior_basis'), 'prior_basis')
    elif 'prior_basis' in q:
        nonblank(q['prior_basis'], 'prior_basis')

    records = bounded_list(q['evidence'], MAX_RECORDS, 'evidence')
    record_time = {}
    diagnostics = []
    for r in records:
        obj_fields(r, ('id', 'kind', 'text', 'reference', 'published_at', 'known_at'),
                   ('origin', 'parents', 'veritas'))
        for k in ('id', 'text', 'reference'):
            nonblank(r[k], k)
        pub, known = utc(r['published_at']), utc(r['known_at'])
        if pub > known or known > issued:
            raise ValueError(f"{r['id']}: evidence unavailable by issue time")
        record_time[r['id']] = known
        if 'veritas' in r:
            v = r['veritas']
            obj_fields(v, ('version', 'status', 'input_sha256'), ('context_score', 'entropy', 'response_sha256'))
            if 'response_sha256' in v and (not isinstance(v['response_sha256'], str) or len(v['response_sha256']) != 64 or any(c not in '0123456789abcdef' for c in v['response_sha256'])):
                raise ValueError('invalid Veritas response digest')
            nonblank(v['version'], 'Veritas version')
            if v['status'] not in {'ok', 'advisory', 'error', 'unknown'}:
                raise ValueError('unknown Veritas status')
            if v['input_sha256'] != text_digest(r['text']):
                raise ValueError('Veritas input digest must match evidence text')
            for k in ('context_score', 'entropy'):
                if k in v:
                    finite_number(v[k], k, 0, 1)
            diagnostics.append({'source_id': r['id'], **v})
    by_id = validate(records) if records else {}
    ancestry(by_id)
    for r in records:
        for parent in r.get('parents', []):
            if record_time[parent] > record_time[r['id']]:
                raise ValueError('derived record predates its parent')
    source_ids = {k for k, r in by_id.items() if r['kind'] == 'source'}
    groups = bounded_list(q['groups'], MAX_GROUPS, 'groups')
    used, groups_seen = set(), set()
    log_terms, contributions = [], []
    for g in groups:
        obj_fields(g, ('id', 'source_ids', 'likelihood_ratio', 'basis'))
        key = nonblank(g['id'], 'group id')
        nonblank(g['basis'], 'group basis')
        ids = bounded_list(g['source_ids'], MAX_RECORDS, 'source_ids')
        if not ids or any(not isinstance(i, str) or i not in source_ids for i in ids):
            raise ValueError('only declared independent source roots may contribute')
        if key in groups_seen or len(ids) != len(set(ids)) or used.intersection(ids):
            raise ValueError('overlapping or duplicate scored evidence group')
        groups_seen.add(key)
        used.update(ids)
        lr = finite_number(g['likelihood_ratio'], 'likelihood_ratio', .1, 10)
        log_terms.append(math.log(lr))
        contributions.append({'id': key, 'source_ids': sorted(ids),
                              'likelihood_ratio': lr,
                              'direction': 'supports' if lr > 1 else 'opposes' if lr < 1 else 'neutral'})
    log_odds = math.log(prior / (1 - prior)) + math.fsum(log_terms)
    # Keep strictly inside (0,1), even for many strong declared updates.
    p = max(.001, min(.999, 1 / (1 + math.exp(-log_odds))))
    resonance = audit(records) if records else None
    return {
        'id': q['id'], 'deadline': stamp(q['deadline']),
        'forecast_probability': p, 'prior': prior, 'uniform_baseline': .5,
        'method': 'declared-group-likelihood-v0.1',
        'calibration_status': 'UNVALIDATED',
        'contributions': contributions, 'unscored_source_ids': sorted(source_ids - used),
        'resonance_diagnostic': None if resonance is None else {
            'method': resonance['method'],
            'source_only_weights': resonance['weights']['source_only'],
            'naive_weights': resonance['weights']['each_record_naive'],
            'source_only_leaders': resonance['leaders']['source_only'],
            'eligible_sources': resonance['eligible_sources'],
            'leave_one_source_out': resonance['leave_one_source_out'],
            'not_forecast_probability': True,
        },
        'veritas_diagnostics': diagnostics,
    }


def freeze(spec, issued_at):
    """Construct a deterministic snapshot; CLI controls actual prospective timestamp."""
    obj_fields(spec, ('cohort_id', 'mode', 'questions'))
    nonblank(spec['cohort_id'], 'cohort id')
    if spec['mode'] not in MODES:
        raise ValueError('invalid mode')
    issued = utc(issued_at)
    questions = bounded_list(spec['questions'], MAX_QUESTIONS, 'questions')
    if not questions:
        raise ValueError('empty cohort')
    forecasts, ids = [], set()
    for q in questions:
        result = build_question(q, issued)
        if result['id'] in ids:
            raise ValueError('duplicate forecast question id')
        ids.add(result['id'])
        forecasts.append(result)
    payload = {'schema': SCHEMA, 'issued_at': stamp(issued),
               'external_timestamp_verified': False,
               'spec': spec, 'forecasts': forecasts}
    return {'payload': payload, 'sha256': digest(payload)}


def verify(packet, expected_sha):
    obj_fields(packet, ('payload', 'sha256'))
    if digest(packet['payload']) != packet['sha256'] or packet['sha256'] != expected_sha:
        raise ValueError('snapshot or external anchor mismatch')
    p = packet['payload']
    obj_fields(p, ('schema', 'issued_at', 'external_timestamp_verified', 'spec', 'forecasts'))
    if p['schema'] != SCHEMA or freeze(p['spec'], p['issued_at']) != packet:
        raise ValueError('incompatible schema or inconsistent frozen computation')
    return p


def score(packet, expected_sha, resolutions, evaluated_at):
    p = verify(packet, expected_sha)
    at = utc(evaluated_at)
    issued = utc(p['issued_at'])
    if at < issued:
        raise ValueError('evaluation before forecast issue')
    by_id = {q['id']: q for q in p['forecasts']}
    outcomes = {}
    for r in bounded_list(resolutions, MAX_QUESTIONS, 'resolutions'):
        obj_fields(r, ('id', 'outcome', 'known_at', 'reference', 'basis'))
        k = nonblank(r['id'], 'resolution id')
        if k not in by_id or k in outcomes:
            raise ValueError('unknown or duplicate resolution id')
        if r['outcome'] not in {'YES', 'NO', 'UNKNOWN', 'CANCELLED'}:
            raise ValueError('bad resolution outcome')
        nonblank(r['reference'], 'resolution reference')
        nonblank(r['basis'], 'resolution basis')
        when = utc(r['known_at'])
        if when < utc(by_id[k]['deadline']) or when > at:
            raise ValueError('resolution must be recorded within evaluation window after deadline')
        outcomes[k] = r
    rows, scored = [], []
    for k, f in by_id.items():
        row = {'id': k, 'probability': f['forecast_probability'], 'prior': f['prior']}
        if utc(f['deadline']) > at:
            row['status'] = 'PENDING'
        elif k not in outcomes:
            row['status'] = 'MISSING'
        else:
            r = outcomes[k]
            row['status'] = r['outcome']
            if r['outcome'] in {'YES', 'NO'}:
                y = int(r['outcome'] == 'YES')
                row.update({'observed': y, 'brier': (f['forecast_probability']-y)**2,
                            'prior_brier': (f['prior']-y)**2,
                            'uniform_brier': (.5-y)**2})
                scored.append(row)
        rows.append(row)
    counts = {s: sum(r['status'] == s for r in rows) for s in
              ('PENDING','MISSING','UNKNOWN','CANCELLED','YES','NO')}
    def mean(k):
        return math.fsum(r[k] for r in scored)/len(scored) if scored else None
    brier, base, prior = mean('brier'), mean('uniform_brier'), mean('prior_brier')
    # Coarse fixed bins are descriptive only; small N is not calibration proof.
    bins = []
    for i in range(5):
        bucket = [r for r in scored if min(4, int(r['probability']*5)) == i]
        bins.append({'lower': i/5, 'upper': (i+1)/5, 'n': len(bucket),
                     'mean_probability': math.fsum(r['probability'] for r in bucket)/len(bucket) if bucket else None,
                     'observed_frequency': math.fsum(r['observed'] for r in bucket)/len(bucket) if bucket else None})
    due = len(rows)-counts['PENDING']
    report = {'schema': SCHEMA, 'cohort_sha256': expected_sha,
              'resolution_sha256': digest(resolutions),
              'mode': p['spec']['mode'], 'evaluated_at': stamp(at),
              'cohort_size': len(rows), 'due': due, 'scored': len(scored),
              'coverage_of_due': len(scored)/due if due else None,
              'counts': counts, 'rows': rows, 'brier': brier,
              'uniform_brier': base, 'prior_brier': prior,
              'brier_improvement_vs_uniform': base-brier if scored else None,
              'brier_improvement_vs_prior': prior-brier if scored else None,
              'calibration_bins': bins,
              'calibration_status': 'UNVALIDATED',
              'warning': 'Matched resolved subset only; missing outcomes and selection bias may invalidate comparisons. No automatic claims or updates.'}
    return report


def load(path):
    def pairs(xs):
        obj = {}
        for k, v in xs:
            if k in obj:
                raise ValueError('duplicate JSON key')
            obj[k] = v
        return obj
    return json.loads(Path(path).read_text(encoding='utf-8'), object_pairs_hook=pairs,
                      parse_constant=lambda x: (_ for _ in ()).throw(ValueError('nonfinite JSON value')))


def save_new(path, obj):
    with Path(path).open('x', encoding='utf-8') as f:
        f.write(json.dumps(obj, ensure_ascii=False, sort_keys=True, indent=2, allow_nan=False)+'\n')


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    sub = parser.add_subparsers(dest='command', required=True)
    f = sub.add_parser('freeze')
    f.add_argument('spec')
    f.add_argument('output')
    f.add_argument('--as-of', help='required for synthetic/retrospective; forbidden for prospective')
    s = sub.add_parser('score')
    s.add_argument('snapshot')
    s.add_argument('resolutions')
    s.add_argument('output')
    s.add_argument('--expect-sha256', required=True)
    s.add_argument('--as-of', help='synthetic/retrospective evaluation time; prospective uses current UTC')
    v = sub.add_parser('import-veritas')
    v.add_argument('text_file')
    v.add_argument('analysis_json')
    v.add_argument('output')
    v.add_argument('--version', required=True)
    args = parser.parse_args()
    try:
        if args.command == 'import-veritas':
            # Do not strip or rewrite the input: it must match exact article_text.
            text = Path(args.text_file).read_bytes().decode('utf-8')
            observation = veritas_observation(load(args.analysis_json), text, args.version)
            save_new(args.output, observation)
            print(digest(observation))
        elif args.command == 'freeze':
            spec = load(args.spec)
            mode = spec.get('mode')
            if (mode == 'prospective') == bool(args.as_of):
                raise ValueError('prospective uses current UTC; synthetic/retrospective require --as-of')
            packet = freeze(spec, args.as_of or stamp(datetime.now(timezone.utc)))
            save_new(args.output, packet)
            print(packet['sha256'])
        else:
            packet = load(args.snapshot)
            p = verify(packet, args.expect_sha256)
            mode = p['spec']['mode']
            if (mode == 'prospective') == bool(args.as_of):
                raise ValueError('prospective uses current UTC; synthetic/retrospective require --as-of')
            report = score(packet, args.expect_sha256, load(args.resolutions),
                           args.as_of or stamp(datetime.now(timezone.utc)))
            save_new(args.output, report)
            print(digest(report))
    except (ValueError, KeyError, TypeError, OSError, ArithmeticError) as exc:
        parser.exit(2, f'forecast: {exc}\n')


if __name__ == '__main__':
    main()
