"""Experimental, offline sensory forecasting and chronological calibration (v0.3).

Never activates production authority or automatically revises a frozen forecast.
A sensor's score is task-conditional predictive association, not source truth.
"""
from __future__ import annotations

import argparse
import bisect
import collections
import dataclasses
import datetime as dt
import json
import math
import statistics
from pathlib import Path

from foresight_forecast import canonical, digest, utc, stamp, obj_fields, nonblank, finite_number, load, save_new

SCHEMA = 'foresight-sensor-input-v0.3'
REPORT_SCHEMA = 'foresight-sensor-report-v0.3'
CATS = ('POS', 'WEAK_POS', 'NEUTRAL', 'WEAK_NEG', 'NEG')
MISSING = 'MISSING'
INVERT = dict(zip(CATS, reversed(CATS)))
MODES = {'synthetic', 'retrospective-operational-time-mask-not-vintage-blind'}
METHODS = ('uniform', 'seasonal_prior', 'single_sensor', 'adaptive_grouped')
MAX_SOURCE = 40
MAX_CASES = 10000
MAX_OBS = 200000
UTC = dt.timezone.utc


def integer(x, name, lo, hi):
    if isinstance(x, bool) or not isinstance(x, int) or not lo <= x <= hi:
        raise ValueError(f'{name}: integer in [{lo}, {hi}] required')
    return x


def positive(value, name):
    return finite_number(value, name, 1e-9, 1e9)


def limit_probability(p):
    # Explicit bound shared by all scored methods; avoids exact 0/1.
    return max(.001, min(.999, p))


def sign(category):
    if category in ('POS', 'WEAK_POS'):
        return 1
    if category in ('NEG', 'WEAK_NEG'):
        return -1
    return 0


def category(delta, weak, strong=None):
    if delta == 0:
        return 'NEUTRAL'
    name = 'POS' if delta > 0 else 'NEG'
    if strong is None:  # threshold rule: near threshold is weak
        return name if abs(delta) >= weak else 'WEAK_' + name
    if abs(delta) < weak:  # anomaly: negligible departures are neutral
        return 'NEUTRAL'
    return name if abs(delta) >= strong else 'WEAK_' + name


def validate_config(c):
    obj_fields(c, ('max_age_days', 'anomaly_window_count', 'anomaly_min_history',
                   'anomaly_weak_z', 'anomaly_strong_z', 'rolling_training_days',
                   'prior_alpha', 'prior_season_strength', 'lr_alpha',
                   'lr_min_per_class', 'lr_bucket_shrink_strength', 'max_abs_log_lr',
                   'primary_source_id'))
    integer(c['max_age_days'], 'max_age_days', 1, 366)
    integer(c['anomaly_window_count'], 'anomaly_window_count', 2, 365)
    integer(c['anomaly_min_history'], 'anomaly_min_history', 2, c['anomaly_window_count'])
    integer(c['rolling_training_days'], 'rolling_training_days', 1, 100000)
    integer(c['lr_min_per_class'], 'lr_min_per_class', 1, 10000)
    for k in ('anomaly_weak_z', 'anomaly_strong_z', 'prior_alpha', 'prior_season_strength',
              'lr_alpha', 'lr_bucket_shrink_strength'):
        positive(c[k], k)
    if c['anomaly_strong_z'] <= c['anomaly_weak_z']:
        raise ValueError('strong anomaly threshold must exceed weak')
    finite_number(c['max_abs_log_lr'], 'max_abs_log_lr', 0.0001, math.log(10))
    nonblank(c['primary_source_id'], 'primary_source_id')


@dataclasses.dataclass(frozen=True)
class Feature:
    source_id: str
    group: str
    threshold: str
    anomaly: str
    latest_root: str | None
    prior_roots: tuple[str, ...]
    reason: str
    robust_z: float | None = None

    def audit(self):
        return dataclasses.asdict(self)


class Dataset:
    def __init__(self, data):
        obj_fields(data, ('schema', 'study_id', 'mode', 'availability_basis',
                          'scenarios', 'config', 'catalog', 'observations', 'cases'))
        if data['schema'] != SCHEMA or data['mode'] not in MODES:
            raise ValueError('unsupported schema or mode')
        nonblank(data['study_id'], 'study_id')
        nonblank(data['availability_basis'], 'availability_basis')
        self.data = data
        self.config = data['config']
        validate_config(self.config)
        scenarios = data['scenarios']
        if not isinstance(scenarios, list) or not 1 <= len(scenarios) <= 128:
            raise ValueError('scenario count outside limits')
        self.scenarios = {}
        for s in scenarios:
            obj_fields(s, ('id', 'yes', 'no', 'resolution_rule'))
            for v in s.values():
                nonblank(v, 'scenario field')
            if s['id'] in self.scenarios or s['yes'] == s['no']:
                raise ValueError('duplicate scenario or indistinct rivals')
            self.scenarios[s['id']] = s

        self.catalog = {}
        identities = set()
        if not isinstance(data['catalog'], list) or not 1 <= len(data['catalog']) <= MAX_SOURCE:
            raise ValueError('catalog size outside limits')
        for s in data['catalog']:
            obj_fields(s, ('id', 'physical_series', 'reference', 'group_id', 'unit',
                           'threshold', 'weak_margin', 'anomaly_scale_floor'))
            for k in ('id', 'physical_series', 'reference', 'group_id', 'unit'):
                nonblank(s[k], k)
            finite_number(s['threshold'], 'threshold', -1e9, 1e9)
            for k in ('weak_margin', 'anomaly_scale_floor'):
                positive(s[k], k)
            if s['id'] in self.catalog or s['physical_series'] in identities:
                raise ValueError('duplicate sensor or physical series: declare one canonical stream')
            identities.add(s['physical_series'])
            self.catalog[s['id']] = s
        if self.config['primary_source_id'] not in self.catalog:
            raise ValueError('primary sensor must be in catalog')
        self.index = collections.defaultdict(list)
        self.roots = {}
        time_keys = {}
        obs = data['observations']
        if not isinstance(obs, list) or len(obs) > MAX_OBS:
            raise ValueError('observation count outside limits')
        duplicates = 0
        for o in obs:
            obj_fields(o, ('root_id', 'source_id', 'observed_at', 'known_at', 'value', 'reference'))
            for k in ('root_id', 'source_id', 'reference'):
                nonblank(o[k], k)
            sid = o['source_id']
            if sid not in self.catalog:
                raise ValueError('undeclared source')
            observed, known = utc(o['observed_at']), utc(o['known_at'])
            if known < observed:
                raise ValueError('measurement cannot have been known before observation')
            if o['value'] is not None:
                finite_number(o['value'], 'observation value', -1e9, 1e9)
            # Exact duplicates (including semantic timestamps) are idempotent.
            row = {**o, 'observed_at': stamp(observed), 'known_at': stamp(known)}
            if o['root_id'] in self.roots:
                if self.roots[o['root_id']] != row:
                    raise ValueError('conflicting duplicate root; quarantine and revise outside v0.3')
                duplicates += 1
                continue
            key = (sid, observed)
            if key in time_keys:
                raise ValueError('same series/instant with competing root IDs; quarantine')
            time_keys[key] = o['root_id']
            self.roots[o['root_id']] = row
            self.index[sid].append((observed, known, row))
        self.duplicate_rows = duplicates
        self.times = {}
        for sid in self.catalog:
            self.index[sid].sort(key=lambda row: row[0])
            self.times[sid] = [row[0] for row in self.index[sid]]
        self.cases = {}
        case_keys = set()
        if not isinstance(data['cases'], list) or not 1 <= len(data['cases']) <= MAX_CASES:
            raise ValueError('case count outside limits')
        for q in data['cases']:
            obj_fields(q, ('id', 'scenario_id', 'phase', 'issued_at', 'deadline', 'outcome'))
            for k in ('id', 'scenario_id'):
                nonblank(q[k], k)
            if q['scenario_id'] not in self.scenarios or q['phase'] not in ('train', 'test'):
                raise ValueError('unknown scenario or split')
            issue, deadline = utc(q['issued_at']), utc(q['deadline'])
            if deadline <= issue:
                raise ValueError('deadline must follow issue')
            # Prevent repeated issue-time cases from creating pseudo-samples.
            key = (q['scenario_id'], issue)
            if q['id'] in self.cases or key in case_keys:
                raise ValueError('duplicate case or scenario issue instant')
            case_keys.add(key)
            outcome = q['outcome']
            if outcome is not None:
                obj_fields(outcome, ('value', 'known_at', 'reference'))
                if type(outcome['value']) is not bool:
                    raise ValueError('binary outcome must be explicitly true/false or null')
                nonblank(outcome['reference'], 'resolution reference')
                if utc(outcome['known_at']) <= issue:
                    raise ValueError('outcome known before or at forecast issue')
            self.cases[q['id']] = q
        self.ordered = sorted(self.cases.values(), key=lambda q: (utc(q['issued_at']), q['id']))
        for scenario in self.scenarios:
            cases = [q for q in self.ordered if q['scenario_id'] == scenario]
            train = [utc(q['issued_at']) for q in cases if q['phase'] == 'train']
            test = [utc(q['issued_at']) for q in cases if q['phase'] == 'test']
            if train and test and max(train) >= min(test):
                raise ValueError('training labels must precede the test split')
        # Cache only each case's time-masked, outcome-independent features.
        self.features = {q['id']: self.extract(utc(q['issued_at'])) for q in self.ordered}
        self.issue_times = [utc(q['issued_at']) for q in self.ordered]
        self.issue_time = dict(zip((q['id'] for q in self.ordered), self.issue_times))
        self.known_time = {q['id']: utc(q['outcome']['known_at']) for q in self.ordered
                           if q['outcome'] is not None}
        self._last_fit = None


    def extract(self, issue):
        result = []
        c = self.config
        for sid, spec in sorted(self.catalog.items()):
            # Chronological and availability mask both required; a late-arriving
            # old observation does not become knowledge before its known_at.
            i = bisect.bisect_right(self.times[sid], issue)
            available = []
            cursor = i - 1
            while cursor >= 0 and len(available) < c['anomaly_window_count'] + 1:
                observed, known, row = self.index[sid][cursor]
                cursor -= 1
                if known > issue:
                    continue
                available.append((observed, row))
            if not available:
                result.append(Feature(sid, spec['group_id'], MISSING, MISSING,
                                      None, (), 'NO_AVAILABLE_OBSERVATION'))
                continue
            observed, latest = available[0]
            root = latest['root_id']
            if issue - observed > dt.timedelta(days=c['max_age_days']):
                result.append(Feature(sid, spec['group_id'], MISSING, MISSING,
                                      root, (), 'STALE'))
                continue
            if latest['value'] is None:
                result.append(Feature(sid, spec['group_id'], MISSING, MISSING,
                                      root, (), 'REPORTED_MISSING'))
                continue
            threshold = category(latest['value'] - spec['threshold'], spec['weak_margin'])
            # Do not silently fill missing historical readings. Actual distinct,
            # known predecessor roots form the robust baseline; latest excluded.
            prior = [row for _, row in available[1:] if row['value'] is not None]
            refs = tuple(row['root_id'] for row in prior)
            if len(prior) < c['anomaly_min_history']:
                result.append(Feature(sid, spec['group_id'], threshold, MISSING,
                                      root, refs, 'ANOMALY_HISTORY_INSUFFICIENT'))
                continue
            med = statistics.median(row['value'] for row in prior)
            mad = statistics.median(abs(row['value'] - med) for row in prior)
            scale = max(spec['anomaly_scale_floor'], 1.4826 * mad)
            z = (latest['value'] - med) / scale
            anomaly = category(z, c['anomaly_weak_z'], c['anomaly_strong_z'])
            result.append(Feature(sid, spec['group_id'], threshold, anomaly,
                                  root, refs, 'OK', z))
        return result

    def eligible_training(self, q):
        issue = utc(q['issued_at'])
        start = issue - dt.timedelta(days=self.config['rolling_training_days'])
        lo, hi = bisect.bisect_left(self.issue_times, start), bisect.bisect_left(self.issue_times, issue)
        for previous in self.ordered[lo:hi]:
            if previous['scenario_id'] != q['scenario_id'] or previous['outcome'] is None:
                continue
            if self.known_time[previous['id']] >= issue:
                continue
            # When predicting training cases for diagnostics, only previous
            # cases; test outcomes enter later test fits only after resolution.
            yield previous

    def _fit(self, q):
        if self._last_fit is not None and self._last_fit[0] == q['id']:
            return self._last_fit[1]
        issue = self.issue_time[q['id']]
        counts = collections.Counter()
        month_counts = collections.Counter()
        bucket = collections.defaultdict(collections.Counter)
        training_ids = []
        for prev in self.eligible_training(q):
            y = int(prev['outcome']['value'])
            counts[y] += 1
            if self.issue_time[prev['id']].month == issue.month:
                month_counts[y] += 1
            training_ids.append((prev['id'], prev['outcome']['value'], prev['outcome']['known_at'], prev['outcome']['reference']))
            for f in self.features[prev['id']]:
                for channel in ('threshold', 'anomaly'):
                    key = (f.source_id, channel)
                    cat = getattr(f, channel)
                    if cat != MISSING:
                        bucket[key][(y, cat)] += 1
        self._last_fit = (q['id'], (counts, month_counts, bucket, training_ids))
        return self._last_fit[1]

    def predict(self, case_id, stress='none', light=False):
        if stress not in ('none', 'missing_all', 'reverse_all'):
            raise ValueError('unsupported stress')
        q = self.cases[case_id]
        issue = self.issue_time[q['id']]
        counts, month_counts, bucket, training_ids = self._fit(q)
        prior_alpha = self.config['prior_alpha']
        overall = (counts[1] + prior_alpha) / (sum(counts.values()) + 2 * prior_alpha)
        strength = self.config['prior_season_strength']
        prior = (month_counts[1] + strength * overall) / (sum(month_counts.values()) + strength)
        prior = limit_probability(prior)
        odds = math.log(prior / (1 - prior))
        contributions = []
        by_group = collections.defaultdict(list)
        raw_direction = collections.defaultdict(set)
        lr_direction = collections.defaultdict(set)
        single_lr = 0.
        f_audit = []
        for f in self.features[q['id']]:
            sensor_weights = []
            for channel in ('threshold', 'anomaly'):
                original = getattr(f, channel)
                cat = original
                if stress == 'missing_all':
                    cat = MISSING
                elif stress == 'reverse_all' and cat != MISSING:
                    cat = INVERT[cat]
                b = bucket[(f.source_id, channel)]
                metrics = calibrated_category(b, cat, self.config)
                # Equal feature mixture within one sensor; absent or
                # insufficiently-labeled channel cannot become negative evidence.
                if metrics['status'] == 'CALIBRATED_FROM_PAST':
                    sensor_weights.append(metrics['log_lr'])
                    if metrics['log_lr']:
                        lr_direction[f.group].add(1 if metrics['log_lr'] > 0 else -1)
                if sign(cat):
                    raw_direction[f.group].add(sign(cat))
                if f.source_id == self.config['primary_source_id'] and channel == 'threshold':
                    single_lr = metrics['log_lr']
                if not light:
                    contributions.append({'source_id': f.source_id, 'group_id': f.group,
                                          'channel': channel, 'actual_category': original,
                                          'used_category': cat, **metrics})
            if sensor_weights:
                by_group[f.group].append((f.source_id, math.fsum(sensor_weights) / len(sensor_weights)))
            if not light:
                f_audit.append(f.audit())
        # Each declared dependence group contributes one bounded mean,
        # regardless of number of stations/features; this does not establish
        # independence of separate declared groups.
        group_scores = {key: math.fsum(v for _, v in values) / len(values)
                        for key, values in sorted(by_group.items())}
        def update(log_lr):
            if log_lr == 0:
                return prior
            x = max(-40., min(40., odds + log_lr))
            return limit_probability(1 / (1 + math.exp(-x)))
        predictions = {
            'uniform': .5,
            'seasonal_prior': prior,
            'single_sensor': update(single_lr),
            'adaptive_grouped': update(math.fsum(group_scores.values())),
        }
        row = {
            'case_id': q['id'], 'scenario_id': q['scenario_id'],
            'issued_at': stamp(issue), 'deadline': stamp(utc(q['deadline'])),
            'p_yes': predictions, 'p_no': {k: 1 - v for k, v in predictions.items()},
            'training_count': sum(counts.values()), 'training_outcome_classes': {'yes': counts[1], 'no': counts[0]},
            'group_count': len(group_scores), 'group_log_lr': group_scores,
            'raw_conflicting_groups': sorted(k for k, v in raw_direction.items() if len(v) > 1),
            'learned_conflicting_groups': sorted(k for k, v in lr_direction.items() if len(v) > 1),
            'sensor_count': len(self.catalog),
            'missing_sources': (len(self.catalog) if stress == 'missing_all'
                                else sum(f.threshold == MISSING for f in self.features[q['id']])),
            'anomaly_sources': (0 if stress == 'missing_all'
                                else sum(sign(f.anomaly) != 0 for f in self.features[q['id']])),
            'weak_sources': (0 if stress == 'missing_all'
                             else sum(f.threshold.startswith('WEAK') or f.anomaly.startswith('WEAK')
                                      for f in self.features[q['id']])),
            'stress': stress,
        }
        if not light:
            # Bind prior resolved labels and only the measurement roots each
            # time-masked candidate actually consulted. Do not bind later
            # measurements or the current/late target outcome to this digest.
            evidence_ids = set()
            for case_key in [case_id] + [r[0] for r in training_ids]:
                for f in self.features[case_key]:
                    if f.latest_root is not None:
                        evidence_ids.add(f.latest_root)
                    evidence_ids.update(f.prior_roots)
            evidence_rows = [self.roots[k] for k in sorted(evidence_ids)]
            row.update({'features': f_audit, 'contributions': contributions,
                        'training_identity_sha256': digest(training_ids),
                        'as_of_measurement_roots': len(evidence_rows),
                        'as_of_measurements_sha256': digest(evidence_rows),
                        'scenario': self.scenarios[q['scenario_id']],
                        'candidate_only': True,
                        'calibration_status': 'RETROSPECTIVE_CANDIDATE_NOT_VALIDATED',
                        'availability_basis': self.data['availability_basis'],
                        'protocol_sha256': digest({'config': self.config,
                            'catalog': [self.catalog[k] for k in sorted(self.catalog)],
                            'scenario': self.scenarios[q['scenario_id']],
                            'availability_basis': self.data['availability_basis']})})
        return row


def calibrated_category(bucket, cat, c):
    n = {y: sum(bucket[(y, k)] for k in CATS) for y in (0, 1)}
    total = sum(n.values())
    raw_hits = sum(bucket[(y, k)] for y in (0, 1) for k in CATS
                   if sign(k) == (1 if y else -1))
    directional_n = sum(bucket[(y, k)] for y in (0, 1) for k in CATS if sign(k))
    observed_n = (0 if cat == MISSING else sum(bucket[(y, cat)] for y in (0, 1)))
    row = {
        'resolved_observed': total, 'class_yes': n[1], 'class_no': n[0],
        'directional_n': directional_n, 'directional_hits': raw_hits,
        'directional_accuracy_shrunk': (raw_hits + 2) / (directional_n + 4),
        'category_n': observed_n, 'log_lr': 0., 'status': 'INSUFFICIENT_CLASS_SUPPORT',
    }
    if cat == MISSING:
        row['status'] = 'MISSING_NO_WEIGHT'
        return row
    if min(n.values()) < c['lr_min_per_class'] or not observed_n:
        return row
    a = c['lr_alpha']
    yes = (bucket[(1, cat)] + a) / (n[1] + len(CATS)*a)
    no = (bucket[(0, cat)] + a) / (n[0] + len(CATS)*a)
    shrink = observed_n / (observed_n + c['lr_bucket_shrink_strength'])
    cap = c['max_abs_log_lr']
    log_lr = max(-cap, min(cap, math.log(yes / no) * shrink))
    row.update(status='CALIBRATED_FROM_PAST', log_lr=log_lr, shrink=shrink,
               p_category_given_yes=yes, p_category_given_no=no,
               likelihood_ratio=math.exp(log_lr))
    return row


def metric(rows, method):
    n = len(rows)
    if not n:
        return {'n': 0, 'brier': None, 'bins': []}
    pairs = [(r['p_yes'][method], int(r['outcome'])) for r in rows]
    error = math.fsum((p - y)**2 for p, y in pairs) / n
    bins = []
    for i in range(10):
        b = [(p, y) for p, y in pairs if min(9, int(p * 10)) == i]
        if b:
            bins.append({'bin': i, 'n': len(b), 'mean_probability': math.fsum(p for p, _ in b)/len(b),
                         'event_rate': sum(y for _, y in b)/len(b)})
    return {'n': n, 'brier': error,
            'log_loss': -math.fsum(y*math.log(p)+(1-y)*math.log(1-p) for p, y in pairs)/n,
            'bins': bins}


def replay(data, stresses=('none', 'missing_all', 'reverse_all')):
    ds = Dataset(data)
    if not stresses or len(set(stresses)) != len(stresses):
        raise ValueError('invalid stress list')
    tests = [q for q in ds.ordered if q['phase'] == 'test']
    report = {
        'schema': REPORT_SCHEMA, 'study_id': data['study_id'], 'mode': data['mode'],
        'availability_basis': data['availability_basis'], 'input_sha256': digest(data),
        'candidate_only': True, 'production_authority': False,
        'registered_scenarios': list(ds.scenarios.values()),
        'unique_observations': len(ds.roots), 'duplicate_rows': ds.duplicate_rows,
        'train_issues': len(ds.ordered) - len(tests), 'test_issues': len(tests),
        'test_cases_missing_outcome': sum(q['outcome'] is None for q in tests),
        'status': 'NO_RESOLVED_TEST_OUTCOMES' if not any(q['outcome'] is not None for q in tests)
                  else 'RETROSPECTIVE_OR_SYNTHETIC_CANDIDATE_NOT_VALIDATED',
        'experiments': {},
    }
    variants = {stress: {'rows': [], 'missing': 0, 'weak': 0, 'anomaly': 0,
                         'conflict': 0, 'learned_conflict': 0, 'no_group': 0}
                for stress in stresses}
    for q in tests:
        for stress in stresses:
            prediction = ds.predict(q['id'], stress=stress, light=True)
            v = variants[stress]
            v['missing'] += prediction['missing_sources']
            v['anomaly'] += prediction['anomaly_sources'] != 0
            v['weak'] += prediction['weak_sources'] != 0
            v['conflict'] += bool(prediction['raw_conflicting_groups'])
            v['learned_conflict'] += bool(prediction['learned_conflicting_groups'])
            v['no_group'] += not prediction['group_count']
            if q['outcome'] is not None:
                v['rows'].append({**prediction, 'outcome': q['outcome']['value']})
    for stress, v in variants.items():
        rows = v['rows']
        scores = {m: metric(rows, m) for m in METHODS}
        groups = collections.defaultdict(list)
        for row in rows:
            groups[(row['scenario_id'], utc(row['issued_at']).year)].append(row)
        year_scores = {f'{sid}:{year}': {m: metric(rs, m)['brier'] for m in METHODS} | {'n': len(rs)}
                       for (sid, year), rs in sorted(groups.items())}
        report['experiments'][stress] = {
            'scores': scores, 'by_scenario_year': year_scores, 'denominator': len(rows),
            'paired_case_ids_sha256': digest([r['case_id'] for r in rows]),
            'paired_predictions_sha256': digest(rows),
            'missing_source_instances': v['missing'], 'source_instances': len(tests)*len(ds.catalog),
            'issues_with_weak_signals': v['weak'], 'issues_with_anomaly': v['anomaly'],
            'issues_with_raw_conflict': v['conflict'], 'issues_with_learned_conflict': v['learned_conflict'],
            'issues_without_usable_group': v['no_group'],
        }
    return report


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    sub = parser.add_subparsers(dest='command', required=True)
    rep = sub.add_parser('replay', help='chronological matched-score replay; no live actions')
    rep.add_argument('input', type=Path)
    rep.add_argument('output', type=Path)
    pred = sub.add_parser('assess', help='explain one time-masked candidate forecast and rivals')
    pred.add_argument('input', type=Path)
    pred.add_argument('case_id')
    pred.add_argument('output', type=Path)
    args = parser.parse_args()
    data = load(args.input)
    result = replay(data) if args.command == 'replay' else Dataset(data).predict(args.case_id)
    save_new(args.output, {'payload': result, 'sha256': digest(result)})
    print(digest(result))


if __name__ == '__main__':
    main()
