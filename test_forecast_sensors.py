"""Sensor v0.3 synthetic controls; no real-world claim."""
import copy
import datetime as dt
import json
import math
import random
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

from foresight_sensors import (Dataset, MISSING, SCHEMA, category, calibrated_category,
                              replay, METHODS, digest)
from collections import Counter


def demo(n=144):
    """Fixed-seed deliberately learnable toy domain; not validation data."""
    rng = random.Random(37)
    d = dt.date(2020,1,1)
    cfg = {'max_age_days': 2, 'anomaly_window_count': 10, 'anomaly_min_history': 5,
           'anomaly_weak_z': 1., 'anomaly_strong_z': 2., 'rolling_training_days': 180,
           'prior_alpha': 1., 'prior_season_strength': 30., 'lr_alpha': 2.,
           'lr_min_per_class': 5, 'lr_bucket_shrink_strength': 12., 'max_abs_log_lr': math.log(4),
           'primary_source_id': 'a'}
    catalog=[{'id':k,'physical_series':'SYNTHETIC:'+k,'reference':'synthetic:'+k,
              'group_id':'g' if k in ('a','b') else 'h','unit':'arbitrary',
              'threshold':0.,'weak_margin':1.,'anomaly_scale_floor':.5} for k in ('a','b','c')]
    cases, obs = [], []
    for i in range(n):
        day = d + dt.timedelta(days=i)
        y = bool(rng.getrandbits(1))
        issue = day.isoformat()+'T12:00:00Z'
        for k, acc in [('a',.9),('b',.15),('c',.75)]:
            s = 1 if (rng.random()<acc)==y else -1
            v = (0.25 if i%7==0 else 4.)*s
            if (i%13==0 and k=='c'):
                v=None
            obs.append({'root_id':f'{k}:{i}','source_id':k,'observed_at':day.isoformat()+'T00:00:00Z',
                 'known_at':day.isoformat()+'T06:00:00Z','value':v,'reference':f'synthetic:{k}:{i}'})
        case={'id':f'q{i:03}', 'scenario_id':'Y','phase':'train' if i < n*2//3 else 'test',
              'issued_at':issue,'deadline':(day+dt.timedelta(days=1)).isoformat()+'T23:59:59Z',
              'outcome':{'value':y,'known_at':(day+dt.timedelta(days=2)).isoformat()+'T12:00:00Z',
                         'reference':f'synthetic:event:{i}'}}
        cases.append(case)
    return {'schema':SCHEMA,'study_id':'TOY-37','mode':'synthetic','availability_basis':'synthetic timestamps',
            'scenarios':[{'id':'Y','yes':'toy event','no':'no toy event','resolution_rule':'seeded label'}],
            'config':cfg,'catalog':catalog,'observations':obs,'cases':cases}


class SensorContractTests(unittest.TestCase):
    def setUp(self):
        self.data=demo()

    def forecast(self, data=None, id='q100'):
        return Dataset(self.data if data is None else data).predict(id)

    def test_exact_duplicate_no_new_evidence(self):
        a=self.forecast()
        d=copy.deepcopy(self.data); d['observations'] += copy.deepcopy(d['observations'][:50])
        self.assertEqual(self.forecast(d),a)
        self.assertEqual(Dataset(d).duplicate_rows,50)

    def test_conflicting_duplicate_quarantined(self):
        d=copy.deepcopy(self.data); r=copy.deepcopy(d['observations'][0]); r['value']=42
        d['observations'].append(r)
        with self.assertRaisesRegex(ValueError,'conflicting duplicate'):
            Dataset(d)

    def test_competing_root_same_series_time_quarantined(self):
        d=copy.deepcopy(self.data); r=copy.deepcopy(d['observations'][0]); r['root_id']='reprint'
        d['observations'].append(r)
        with self.assertRaisesRegex(ValueError,'competing root'):
            Dataset(d)

    def test_alias_catalog_not_independent(self):
        d=copy.deepcopy(self.data); r=copy.deepcopy(d['catalog'][0]); r['id']='copy'; r['group_id']='fake-independent'
        d['catalog'].append(r)
        with self.assertRaisesRegex(ValueError,'duplicate sensor or physical'):
            Dataset(d)

    def test_availability_and_order(self):
        d=copy.deepcopy(self.data)
        a=self.forecast(d)
        # q100 issue: a:101 observed later; b:100 report still later, must use b:99.
        d['observations'][101*3]['value']=999.
        random.Random(99).shuffle(d['observations']); random.Random(73).shuffle(d['cases'])
        self.assertEqual(self.forecast(d),a)
        for o in d['observations']:
            if o['root_id']=='b:100':
                o['known_at']='2020-04-10T12:00:01Z'  # 100 days after Jan 1, just after issue
        b=self.forecast(d)
        self.assertEqual(next(f for f in b['features'] if f['source_id']=='b')['latest_root'],'b:99')

    def test_future_labels_cannot_change_forecast(self):
        d=copy.deepcopy(self.data)
        base=self.forecast(d)
        # q98 is resolved exactly at q100 issue, q99 later, q100 is current.
        for q in d['cases'][98:]:
            q['outcome']['value']=not q['outcome']['value']
        self.assertEqual(self.forecast(d),base)

    def test_resolved_label_adapts_past_weights(self):
        d=copy.deepcopy(self.data)
        base=self.forecast(d)
        for q in d['cases'][:98]:
            q['outcome']['value']=not q['outcome']['value']
        self.assertNotEqual(base['group_log_lr'],self.forecast(d)['group_log_lr'])

    def test_unknowns_not_false_or_silently_removed(self):
        d=copy.deepcopy(self.data)
        d['cases'][103]['outcome']=None
        r=replay(d)
        self.assertEqual(r['test_cases_missing_outcome'],1)
        self.assertEqual(r['test_issues'],48)
        self.assertTrue(all(v['denominator']==47 for v in r['experiments'].values()))
        self.assertEqual(len({v['paired_case_ids_sha256'] for v in r['experiments'].values()}),1)

    def test_no_result_status(self):
        d=copy.deepcopy(self.data)
        for q in d['cases']:
            if q['phase']=='test': q['outcome']=None
        r=replay(d)
        self.assertEqual(r['status'],'NO_RESOLVED_TEST_OUTCOMES')
        self.assertIsNone(r['experiments']['none']['scores']['adaptive_grouped']['brier'])

    def test_all_missing_is_climatology(self):
        p=Dataset(self.data).predict('q100','missing_all')
        self.assertEqual(p['missing_sources'],3)
        self.assertEqual(p['group_count'],0)
        self.assertEqual(p['p_yes']['adaptive_grouped'],p['p_yes']['seasonal_prior'])
        self.assertEqual(p['p_yes']['single_sensor'],p['p_yes']['seasonal_prior'])

    def test_rival_complements_and_group_bounded(self):
        p=self.forecast()
        self.assertEqual(p['scenario']['no'],'no toy event')
        for method in METHODS:
            self.assertAlmostEqual(p['p_yes'][method]+p['p_no'][method],1.)
        self.assertLessEqual(len(p['group_log_lr']),2)
        self.assertTrue(all(abs(v)<=math.log(4)+1e-12 for v in p['group_log_lr'].values()))
        self.assertEqual(len([c for c in p['contributions'] if c['group_id']=='g']),4)

    def test_other_rival_set_no_cross_training(self):
        d=copy.deepcopy(self.data); d['scenarios'].append({'id':'Z','yes':'Z','no':'not Z','resolution_rule':'distinct'})
        for q in copy.deepcopy(d['cases']):
            q['scenario_id']='Z'; q['id']='z'+q['id']; q['outcome']['value']=not q['outcome']['value']
            d['cases'].append(q)
        self.assertEqual(self.forecast(), self.forecast(d))

    def test_weak_and_robust_anomaly(self):
        self.assertEqual(category(.5,1.),'WEAK_POS')
        self.assertEqual(category(-.5,1.),'WEAK_NEG')
        self.assertEqual(category(1.5,1.,2.),'WEAK_POS')
        self.assertEqual(category(.5,1.,2.),'NEUTRAL')
        ds=Dataset(self.data)
        f=[f for fs in ds.features.values() for f in fs if f.robust_z is not None]
        self.assertTrue(any(x.anomaly in ('POS','NEG') for x in f))
        self.assertTrue(any(x.threshold in ('WEAK_POS','WEAK_NEG') for x in f))

    def test_small_counts_shrink(self):
        c=self.data['config']
        r=calibrated_category(Counter({(1,'POS'):1,(0,'NEG'):1}),'POS',c)
        self.assertEqual(r['log_lr'],0.)
        self.assertEqual(r['status'],'INSUFFICIENT_CLASS_SUPPORT')
        r=calibrated_category(Counter({(1,'POS'):5,(0,'NEG'):5}),'POS',c)
        self.assertGreater(r['likelihood_ratio'],1.)
        self.assertLess(r['likelihood_ratio'],4.)
        self.assertLess(r['shrink'],.5)

    def test_reverse_sensor_shift_is_visible(self):
        r=replay(self.data); a=r['experiments']['none']; b=r['experiments']['reverse_all']
        self.assertEqual(a['paired_case_ids_sha256'],b['paired_case_ids_sha256'])
        self.assertGreater(a['issues_with_raw_conflict'],0)
        self.assertLess(a['scores']['adaptive_grouped']['brier'],b['scores']['adaptive_grouped']['brier'])

    def test_stale_and_missing_no_weight(self):
        d=copy.deepcopy(self.data)
        for o in d['observations']:
            if o['source_id']=='a' and int(o['root_id'].split(':')[1]) in (98,99,100):
                o['value']=None
        f=next(f for f in self.forecast(d)['features'] if f['source_id']=='a')
        self.assertEqual(f['threshold'],MISSING)
        self.assertEqual(f['reason'],'REPORTED_MISSING')
        d['observations']=[o for o in d['observations'] if o['source_id']!='a' or int(o['root_id'].split(':')[1]) not in (98,99,100)]
        f=next(f for f in self.forecast(d)['features'] if f['source_id']=='a')
        self.assertEqual(f['reason'],'STALE')

    def test_ambiguous_binary_outcome_rejected(self):
        d=copy.deepcopy(self.data); d['cases'][0]['outcome']['value']=0
        with self.assertRaisesRegex(ValueError,'binary outcome'):
            Dataset(d)

    def test_cli_assess_append_only(self):
        with tempfile.TemporaryDirectory() as path:
            p=Path(path); source=p/'input.json'; output=p/'prediction.json'
            source.write_text(json.dumps(self.data),encoding='utf-8')
            cmd=[sys.executable,'-B','foresight_sensors.py','assess',str(source),'q100',str(output)]
            a=subprocess.run(cmd,capture_output=True,check=True)
            data=json.loads(output.read_text())
            self.assertEqual(data['sha256'],digest(data['payload']))
            self.assertEqual(a.stdout.decode().strip(),data['sha256'])
            b=subprocess.run(cmd,capture_output=True)
            self.assertNotEqual(b.returncode,0)
            self.assertEqual(json.loads(output.read_text()),data)


if __name__ == '__main__':
    unittest.main()
