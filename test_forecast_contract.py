import copy
import json
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path
from foresight_forecast import freeze, score, verify, digest, text_digest, veritas_observation

ISSUE='2026-01-01T00:00:00Z'
DUE='2026-01-05T00:00:00Z'
EVAL='2026-01-06T00:00:00Z'


def record(id='s1', text='Solar energy increased.'):
    return {'id':id,'kind':'source','origin':id,'text':text,
            'reference':'synthetic:'+id,'published_at':ISSUE,'known_at':ISSUE}


def spec():
    return {'cohort_id':'synthetic-test','mode':'synthetic','questions':[{
        'id':'a','question':'Will simulated milestone A occur?',
        'yes_rule':'Fixture reports A complete by deadline.',
        'no_rule':'Fixture explicitly reports A absent by deadline.',
        'deadline':DUE,'resolution_source':'synthetic outcome register',
        'prior':.5,'evidence':[record()],
        'groups':[{'id':'g1','source_ids':['s1'],'likelihood_ratio':3,
                   'basis':'assumed synthetic support, not inferred from text'}]}]}


def resolution(k='a', outcome='YES', when=EVAL):
    return {'id':k,'outcome':outcome,'known_at':when,
            'reference':'synthetic:outcome','basis':'fixture evidence'}


class Contract(unittest.TestCase):
    def assert_rejected(self, change):
        s=spec()
        change(s['questions'][0])
        with self.assertRaises((ValueError,TypeError)):
            freeze(s, ISSUE)

    def test_freeze_and_brier(self):
        p=freeze(spec(), ISSUE)
        self.assertAlmostEqual(p['payload']['forecasts'][0]['forecast_probability'],.75)
        r=score(p,p['sha256'],[resolution()],EVAL)
        self.assertAlmostEqual(r['brier'],.0625)
        self.assertAlmostEqual(r['uniform_brier'],.25)
        self.assertAlmostEqual(r['brier_improvement_vs_uniform'],.1875)
        self.assertEqual(r['calibration_status'],'UNVALIDATED')

    def test_counterevidence(self):
        s=spec()
        q=s['questions'][0]
        q['evidence'].append(record('s2','AI model compute'))
        q['groups'].append({'id':'g2','source_ids':['s2'],'likelihood_ratio':1/3,'basis':'opposes'})
        p=freeze(s,ISSUE)
        self.assertAlmostEqual(p['payload']['forecasts'][0]['forecast_probability'],.5)

    def test_resonance_separate_and_reprint(self):
        s=spec(); q=s['questions'][0]
        q['evidence'].append({'id':'reprint','kind':'reprint','parents':['s1'],
                             'text':'AI model compute data neural automation',
                             'reference':'synthetic:echo','published_at':ISSUE,'known_at':ISSUE})
        a=freeze(spec(),ISSUE)['payload']['forecasts'][0]
        b=freeze(s,ISSUE)['payload']['forecasts'][0]
        self.assertEqual(a['forecast_probability'], b['forecast_probability'])
        self.assertEqual(a['resonance_diagnostic']['source_only_weights'],
                         b['resonance_diagnostic']['source_only_weights'])
        self.assertNotEqual(a['resonance_diagnostic']['naive_weights'],
                            b['resonance_diagnostic']['naive_weights'])

    def test_unknown_origin_and_reprint_cannot_score(self):
        for kind in ('generated','unknown','reprint','interpretation'):
            with self.subTest(kind=kind):
                def change(q):
                    r=record('d'); r.pop('origin'); r['kind']=kind
                    if kind in ('reprint','interpretation'): r['parents']=['s1']
                    q['evidence'].append(r); q['groups'][0]['source_ids']=['d']
                self.assert_rejected(change)

    def test_duplicate_origin(self):
        def change(q):
            r=record('s2'); r['origin']='s1'; q['evidence'].append(r)
        self.assert_rejected(change)

    def test_overlap(self):
        self.assert_rejected(lambda q:q['groups'].append({'id':'g2','source_ids':['s1'],'likelihood_ratio':3,'basis':'duplicate'}))

    def test_future_and_naive_time(self):
        self.assert_rejected(lambda q:q['evidence'][0].update(known_at=EVAL))
        self.assert_rejected(lambda q:q['evidence'][0].update(published_at=EVAL))
        self.assert_rejected(lambda q:q.update(deadline=ISSUE))
        self.assert_rejected(lambda q:q.update(deadline='2026-01-05T00:00:00'))

    def test_veritas_annotation_not_truth(self):
        s=spec(); r=s['questions'][0]['evidence'][0]
        r['veritas']={'version':'v30.8','status':'advisory','context_score':.25,'input_sha256':text_digest(r['text'])}
        a=freeze(s,ISSUE)['payload']['forecasts'][0]
        self.assertAlmostEqual(a['forecast_probability'],.75)
        self.assertEqual(a['veritas_diagnostics'][0]['status'],'advisory')
        r['text']='modified'
        with self.assertRaises(ValueError): freeze(s,ISSUE)

    def test_import_veritas_full_scope(self):
        text = 'Test evidence.'
        a = {'article_text':text,'analysis_scope':{'truncated':False,'analyzed_words':2,'input_words':2},
             'context_completeness':{'score':.25},'entropy':.15,'triggered_count':0,
             'status':'VERIFIED'}
        v = veritas_observation(a,text,'synthetic-v30.8')
        self.assertEqual(v['status'],'advisory')
        self.assertEqual(v['input_sha256'],text_digest(text))
        self.assertEqual(v['response_sha256'],digest(a))
        self.assertEqual(veritas_observation({**a,'context_completeness':{'score':0}},text,'test')['status'],'ok')
        with self.assertRaises(ValueError):veritas_observation(a,text+' changed','test')
        a['analysis_scope']['truncated']=True
        with self.assertRaises(ValueError):veritas_observation(a,text,'test')

    def test_finite_and_bounds(self):
        for v in (float('nan'),float('inf'),0,-1,True,'3',11):
            with self.subTest(v=v):
                self.assert_rejected(lambda q:q['groups'][0].update(likelihood_ratio=v))
        self.assert_rejected(lambda q:q.update(prior=.7))
        self.assert_rejected(lambda q:q.update(prior=True))

    def test_prior_only(self):
        s=spec(); q=s['questions'][0]
        q.update(evidence=[],groups=[])
        p=freeze(s,ISSUE)['payload']['forecasts'][0]
        self.assertEqual(p['forecast_probability'],.5)
        self.assertIsNone(p['resonance_diagnostic'])

    def test_frozen_hash_anchor_and_recomputed_tamper(self):
        p=freeze(spec(),ISSUE)
        original=p['sha256']
        p['payload']['forecasts'][0]['forecast_probability']=.99
        with self.assertRaises(ValueError):verify(p,original)
        p['sha256']=digest(p['payload'])
        with self.assertRaises(ValueError):verify(p,original)
        with self.assertRaises(ValueError):verify(p,p['sha256'])

    def test_fixed_denominator_unresolved(self):
        s=spec()
        for k in ('b','c','d','e'):
            q=copy.deepcopy(s['questions'][0]); q['id']=k
            if k=='e':q['deadline']='2026-01-09T00:00:00Z'
            s['questions'].append(q)
        p=freeze(s,ISSUE)
        r=score(p,p['sha256'],[resolution('a'),resolution('b','UNKNOWN'),resolution('c','CANCELLED')],EVAL)
        self.assertEqual(r['counts'],{'PENDING':1,'MISSING':1,'UNKNOWN':1,'CANCELLED':1,'YES':1,'NO':0})
        self.assertEqual(r['coverage_of_due'],.25)
        self.assertEqual(r['scored'],1)
        self.assertEqual(r['cohort_size'],5)

    def test_missing_is_not_no(self):
        p=freeze(spec(),ISSUE)
        r=score(p,p['sha256'],[],EVAL)
        self.assertIsNone(r['brier'])
        self.assertEqual(r['counts']['MISSING'],1)
        self.assertEqual(r['counts']['NO'],0)

    def test_reject_early_late_duplicate_unknown_resolution(self):
        p=freeze(spec(),ISSUE)
        for rs in ([resolution(when=ISSUE)], [resolution(when='2026-02-01T00:00:00Z')],
                   [resolution(),resolution()], [resolution('not-known')]):
            with self.subTest(rs=rs),self.assertRaises(ValueError):
                score(p,p['sha256'],rs,EVAL)

    def test_no_outcome_leakage_fields_and_duplicate_ids(self):
        self.assert_rejected(lambda q:q.update(outcome='YES'))
        s=spec(); s['questions'].append(copy.deepcopy(s['questions'][0]))
        with self.assertRaises(ValueError):freeze(s,ISSUE)

    def test_cli_file_no_overwrite_and_timestamp_mode(self):
        with tempfile.TemporaryDirectory() as t:
            d=Path(t); src=d/'spec.json'; dest=d/'packet.json'; res=d/'res.json'; out=d/'report.json'
            src.write_text(json.dumps(spec()),encoding='utf-8')
            res.write_text(json.dumps([resolution()]),encoding='utf-8')
            def run(*a):
                return subprocess.run([sys.executable,'-B','foresight_forecast.py',*map(str,a)],
                                      capture_output=True,text=True)
            args=('freeze',src,dest,'--as-of',ISSUE)
            result=run(*args);self.assertEqual(result.returncode,0,result.stderr)
            old=dest.read_bytes()
            self.assertNotEqual(run(*args).returncode,0);self.assertEqual(dest.read_bytes(),old)
            h=result.stdout.strip()
            self.assertEqual(run('score',dest,res,out,'--expect-sha256',h,'--as-of',EVAL).returncode,0)
            self.assertNotEqual(run('score',dest,res,d/'wrong.json','--expect-sha256','0'*64,'--as-of',EVAL).returncode,0)
            s=spec();s['mode']='prospective';src.write_text(json.dumps(s),encoding='utf-8')
            self.assertNotEqual(run('freeze',src,d/'bad.json','--as-of',ISSUE).returncode,0)

    def test_negative_control_wrong_prediction(self):
        p=freeze(spec(),ISSUE)
        r=score(p,p['sha256'],[resolution(outcome='NO')],EVAL)
        self.assertAlmostEqual(r['brier'],.5625)
        self.assertLess(r['brier_improvement_vs_uniform'],0)

if __name__ == '__main__':
    unittest.main()
